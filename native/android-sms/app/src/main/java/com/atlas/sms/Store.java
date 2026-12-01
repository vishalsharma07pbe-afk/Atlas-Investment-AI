package com.atlas.sms;

import android.content.Context;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.AtomicFile;
import org.json.JSONObject;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import java.util.Arrays;
import javax.crypto.*;
import javax.crypto.spec.GCMParameterSpec;

/** Config, checkpoint and sanitized pending batch encrypted in app-private storage. */
final class Store {
    static final Object LOCK=new Object();
    private static final String ALIAS="atlas.sms.preview.state.v1";
    private final AtomicFile file;
    Store(Context c){file=new AtomicFile(new File(c.getNoBackupFilesDir(),"sms-state.enc"));}
    private SecretKey key()throws Exception{
        KeyStore ks=KeyStore.getInstance("AndroidKeyStore");ks.load(null);
        if(ks.containsAlias(ALIAS))return (SecretKey)ks.getKey(ALIAS,null);
        if(file.getBaseFile().exists())throw new SecurityException("Encrypted state key missing");
        KeyGenerator g=KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES,"AndroidKeyStore");
        g.init(new KeyGenParameterSpec.Builder(ALIAS,KeyProperties.PURPOSE_ENCRYPT|KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).setKeySize(256).build());
        return g.generateKey();
    }
    JSONObject read()throws Exception{
        if(!file.getBaseFile().exists()&&!new File(file.getBaseFile()+".bak").exists())return null;
        byte[] raw=file.readFully();
        if(raw.length<28||raw.length>700000)throw new SecurityException("Invalid state");
        Cipher c=Cipher.getInstance("AES/GCM/NoPadding");
        c.init(Cipher.DECRYPT_MODE,key(),new GCMParameterSpec(128,Arrays.copyOf(raw,12)));
        c.updateAAD(ALIAS.getBytes(StandardCharsets.UTF_8));
        return new JSONObject(new String(c.doFinal(raw,12,raw.length-12),StandardCharsets.UTF_8));
    }
    void write(JSONObject value)throws Exception{
        byte[] clear=value.toString().getBytes(StandardCharsets.UTF_8);
        if(clear.length>690000)throw new IllegalArgumentException("State capacity");
        Cipher c=Cipher.getInstance("AES/GCM/NoPadding");
        c.init(Cipher.ENCRYPT_MODE,key());c.updateAAD(ALIAS.getBytes(StandardCharsets.UTF_8));
        byte[] cipher=c.doFinal(clear);byte[] iv=c.getIV();
        if(iv.length!=12)throw new SecurityException("Unexpected nonce");
        FileOutputStream f=file.startWrite();
        try{f.write(iv);f.write(cipher);file.finishWrite(f);}catch(Exception e){file.failWrite(f);throw e;}
    }
    void delete()throws Exception{
        file.delete();KeyStore ks=KeyStore.getInstance("AndroidKeyStore");ks.load(null);ks.deleteEntry(ALIAS);
    }
}
