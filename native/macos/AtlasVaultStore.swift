import Foundation
import CoreFoundation
import CryptoKit
import Security
import Darwin

enum VaultFailure: Error { case rejected }
private let limit = 8_000_000
func validProfile(_ s: String) -> Bool {
    s == "default" || s.range(of: "^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$", options: .regularExpression) != nil
}
func validEnvelope(_ raw: String) throws {
    guard raw.utf8.count <= limit,
          let object = try JSONSerialization.jsonObject(with: Data(raw.utf8)) as? [String: Any],
          Set(object.keys) == Set(["version","salt","iv","ciphertext"]),
          let version = object["version"] as? NSNumber, CFGetTypeID(version) != CFBooleanGetTypeID(), version.intValue == 1, version.doubleValue == 1,
          let salt = object["salt"] as? String, let iv = object["iv"] as? String, let cipher = object["ciphertext"] as? String,
          let s = Data(base64Encoded: salt), s.count == 16, s.base64EncodedString() == salt,
          let i = Data(base64Encoded: iv), i.count == 12, i.base64EncodedString() == iv,
          let c = Data(base64Encoded: cipher), c.count >= 16, c.base64EncodedString() == cipher else { throw VaultFailure.rejected }
}
final class AtlasVaultStore {
    private let root: URL
    private let key: SymmetricKey
    private let lockFD: Int32
    private let fm = FileManager.default
    // Directory is owned by this OS user; sandbox adds a per-application boundary.
    // A second process must fail closed rather than race compare-and-swap.
    init(root: URL, syntheticKey: SymmetricKey? = nil) throws {
        self.root = root
        try fm.createDirectory(at: root, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        var info = stat()
        guard lstat(root.path, &info) == 0, (info.st_mode & S_IFMT) == S_IFDIR,
              info.st_uid == getuid(), (info.st_mode & 0o077) == 0 else { throw VaultFailure.rejected }
        let fd = Darwin.open(root.appendingPathComponent(".lock").path, O_CREAT | O_RDWR | O_NOFOLLOW, 0o600)
        guard fd >= 0 else { throw VaultFailure.rejected }
        var lockInfo = stat()
        guard fstat(fd, &lockInfo) == 0, (lockInfo.st_mode & S_IFMT) == S_IFREG, lockInfo.st_uid == getuid(), (lockInfo.st_mode & 0o077) == 0, lockInfo.st_nlink == 1, flock(fd, LOCK_EX | LOCK_NB) == 0 else { Darwin.close(fd); throw VaultFailure.rejected }
        do {
            if let syntheticKey = syntheticKey { key = syntheticKey }
            else {
                let hasRecords = try fm.contentsOfDirectory(atPath: root.path).contains { $0.hasSuffix(".sealed") }
                key = try Self.keychainKey(mayCreate: !hasRecords)
            }
        } catch { Darwin.close(fd); throw error }
        lockFD = fd
    }
    deinit { Darwin.close(lockFD) }
    private static func keychainKey(mayCreate: Bool) throws -> SymmetricKey {
        let query: [String: Any] = [kSecClass as String:kSecClassGenericPassword,
            kSecAttrService as String:"local.atlas.private-preview.native.v1",
            kSecAttrAccount as String:"outer-storage-key"]
        var item: CFTypeRef?
        var read = query
        read[kSecReturnData as String] = true
        read[kSecMatchLimit as String] = kSecMatchLimitOne
        let status = SecItemCopyMatching(read as CFDictionary, &item)
        if status == errSecSuccess, let data = item as? Data, data.count == 32 { return SymmetricKey(data: data) }
        guard status == errSecItemNotFound, mayCreate else { throw VaultFailure.rejected }
        let key = SymmetricKey(size: .bits256)
        var add = query
        add[kSecValueData as String] = key.withUnsafeBytes { Data($0) }
        guard SecItemAdd(add as CFDictionary, nil) == errSecSuccess else { throw VaultFailure.rejected }
        return key
    }
    private func file(_ id: String) throws -> URL {
        guard validProfile(id) else { throw VaultFailure.rejected }
        return root.appendingPathComponent(id + ".sealed", isDirectory: false)
    }
    private func aad(_ id: String) -> Data { Data(("ATLAS native outer v1/" + id).utf8) }
    func profiles() throws -> [String] {
        let files = try fm.contentsOfDirectory(atPath: root.path).filter { $0.hasSuffix(".sealed") }
        guard files.count <= 1000 else { throw VaultFailure.rejected }
        let ids = files.map { String($0.dropLast(7)) }
        guard ids.allSatisfy(validProfile) else { throw VaultFailure.rejected }
        return ids.sorted()
    }
    func read(_ id: String) throws -> String? {
        let url = try file(id)
        let fd = Darwin.open(url.path,O_RDONLY | O_NOFOLLOW | O_NONBLOCK)
        if fd < 0 { if errno == ENOENT { return nil }; throw VaultFailure.rejected }
        let handle = FileHandle(fileDescriptor:fd,closeOnDealloc:true)
        defer { try? handle.close() }
        var info = stat()
        guard fstat(fd,&info)==0, (info.st_mode & S_IFMT) == S_IFREG, info.st_uid == getuid(),
              (info.st_mode & 0o077) == 0, info.st_size >= 28, info.st_size <= limit + 128, info.st_nlink == 1 else { throw VaultFailure.rejected }
        guard let data = try handle.read(upToCount:limit+129), data.count==Int(info.st_size), (try handle.read(upToCount:1) ?? Data()).isEmpty else { throw VaultFailure.rejected }
        let box = try AES.GCM.SealedBox(combined: data)
        let clear = try AES.GCM.open(box, using: key, authenticating: aad(id))
        guard let raw = String(data: clear, encoding: .utf8) else { throw VaultFailure.rejected }
        try validEnvelope(raw)
        return raw
    }
    func replace(_ id: String, expected: String?, next: String?) throws {
        guard try read(id) == expected else { throw VaultFailure.rejected }
        let url = try file(id)
        if let next = next {
            try validEnvelope(next)
            if expected == nil, try profiles().count >= 1000 { throw VaultFailure.rejected }
            let box = try AES.GCM.seal(Data(next.utf8), using: key, authenticating: aad(id))
            guard let bytes = box.combined else { throw VaultFailure.rejected }
            try bytes.write(to: url, options: .atomic)
            guard chmod(url.path, 0o600) == 0 else { throw VaultFailure.rejected }
        } else if expected != nil { try fm.removeItem(at: url) }
    }
}
