// Standalone local owner key helper. No secrets in command-line arguments.
import Foundation
import Security
func fail() -> Never { exit(1) }
guard CommandLine.arguments.count == 3 else { fail() }
let action = CommandLine.arguments[1], account = CommandLine.arguments[2]
guard account.count == 64, account.allSatisfy({ "0123456789abcdef".contains($0) }) else { fail() }
let query: [String: Any] = [kSecClass as String:kSecClassGenericPassword,
 kSecAttrService as String:"local.atlas.finance.source.preview.v1", kSecAttrAccount as String:account]
var bytes: Data
if action == "get" {
 var q=query; q[kSecReturnData as String]=true; q[kSecMatchLimit as String]=kSecMatchLimitOne
 var result:CFTypeRef?
 guard SecItemCopyMatching(q as CFDictionary,&result)==errSecSuccess,let found=result as? Data,found.count==32 else { fail() }
 bytes=found
} else if action == "create" {
 var raw=[UInt8](repeating:0,count:32)
 guard raw.withUnsafeMutableBytes({ SecRandomCopyBytes(kSecRandomDefault,32,$0.baseAddress!) })==errSecSuccess else { fail() }
 bytes=Data(raw)
 var q=query; q[kSecValueData as String]=bytes
 guard SecItemAdd(q as CFDictionary,nil)==errSecSuccess else { fail() }
} else { fail() }
FileHandle.standardOutput.write(Data(bytes.base64EncodedString().utf8))
