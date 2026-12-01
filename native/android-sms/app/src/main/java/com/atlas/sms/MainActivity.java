package com.atlas.sms;

import android.Manifest;
import android.app.*;
import android.content.*;
import android.os.Bundle;
import android.view.WindowManager;
import android.widget.*;
import org.json.JSONObject;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.UUID;

public final class MainActivity extends Activity {
    private static final int PAIR=701, READ=702;
    TextView status;CheckBox consent;
    @Override public void onCreate(Bundle b){
        super.onCreate(b);getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        LinearLayout layout=new LinearLayout(this);layout.setPadding(32,32,32,32);layout.setOrientation(LinearLayout.VERTICAL);
        ScrollView scroll=new ScrollView(this);scroll.addView(layout);setContentView(scroll);
        TextView title=new TextView(this);title.setText("ATLAS · SMS connection");title.setTextSize(24);layout.addView(title);
        TextView info=new TextView(this);info.setText("Test-device preview only. On-device filtering reads only approved sender templates. No personal message, OTP, sender or raw SMS ID leaves the phone. Only sanitized pending payment observations go to your paired private ATLAS receiver. No payments are initiated. Android may refuse restricted SMS permission. Background timing is controlled by Android.");layout.addView(info);
        status=new TextView(this);status.setTextIsSelectable(false);layout.addView(status);
        Button pair=new Button(this);pair.setText("Import private pairing file");pair.setOnClickListener(v->{Intent i=new Intent(Intent.ACTION_OPEN_DOCUMENT).setType("application/json").addCategory(Intent.CATEGORY_OPENABLE);startActivityForResult(i,PAIR);});layout.addView(pair);
        consent=new CheckBox(this);consent.setText("I authorize automatic reading of approved synthetic/test payment SMS on this device");layout.addView(consent);
        Button start=new Button(this);start.setText("Enable / sync now");start.setOnClickListener(v->enable());layout.addView(start);
        Button pause=new Button(this);pause.setText("Pause SMS collection");pause.setOnClickListener(v->pause());layout.addView(pause);
        Button forget=new Button(this);forget.setText("Disconnect and erase device configuration");forget.setOnClickListener(v->new AlertDialog.Builder(this).setTitle("Disconnect SMS?").setMessage("This deletes local pairing, checkpoint and any unsent sanitized batch. Already archived ATLAS records remain. Rotate the receiver capability on your computer too.").setNegativeButton("Cancel",null).setPositiveButton("Disconnect",(d,w)->{try{synchronized(Store.LOCK){new Store(this).delete();}SmsSyncJob.cancel(this);consent.setChecked(false);refresh();}catch(Exception e){status.setText("Disconnect failed; retry.");}}).show());layout.addView(forget);
        Button check=new Button(this);check.setText("Refresh status");check.setOnClickListener(v->refresh());layout.addView(check);
        refresh();
    }
    @Override protected void onResume(){super.onResume();if(status!=null)refresh();}
    private void refresh(){
        try{synchronized(Store.LOCK){JSONObject s=new Store(this).read();status.setText(s==null?"Not paired":(s.getBoolean("enabled")?"Enabled":"Paused")+" · "+(Sync.allowed(this)?"SMS permission granted":"SMS permission not granted")+"\n"+s.optString("status","Paired; waiting for consent")+(s.optString("pending").isEmpty()?"":"\nEncrypted pending batch retained"));}}
        catch(Exception e){status.setText("Encrypted configuration unavailable; no scan performed.");}
    }
    private void enable(){
        if(!consent.isChecked()){status.setText("Explicit consent required.");return;}
        try{synchronized(Store.LOCK){if(new Store(this).read()==null){status.setText("Pair your receiver first.");return;}}
            if(!Sync.allowed(this)){requestPermissions(new String[]{Manifest.permission.READ_SMS},READ);return;}
            activate();
        }catch(Exception e){status.setText("Cannot enable SMS collection.");}
    }
    private void activate()throws Exception{
        synchronized(Store.LOCK){Store store=new Store(this);JSONObject s=store.read();if(s==null||!consent.isChecked()||!Sync.allowed(this))return;
            s.put("enabled",true).put("generation",UUID.randomUUID().toString()).put("status","Scheduled; waiting for Android");store.write(s);}
        try{SmsSyncJob.schedule(this);}catch(Exception e){pause();throw e;}refresh();
    }
    private void pause(){
        try{synchronized(Store.LOCK){Store store=new Store(this);JSONObject s=store.read();if(s!=null){s.put("enabled",false).put("generation",UUID.randomUUID().toString()).put("status","Paused; pending batch retained");store.write(s);}}SmsSyncJob.cancel(this);consent.setChecked(false);refresh();}
        catch(Exception e){SmsSyncJob.cancel(this);status.setText("Scheduling stopped; encrypted state could not be updated.");}
    }
    @Override public void onRequestPermissionsResult(int req,String[] perms,int[] results){
        super.onRequestPermissionsResult(req,perms,results);
        if(req==READ){try{if(Sync.allowed(this)&&consent.isChecked())activate();else status.setText("Android did not grant SMS access. No collection enabled.");}catch(Exception e){status.setText("Could not schedule collection.");}}
    }
    @Override protected void onActivityResult(int req,int result,Intent data){
        super.onActivityResult(req,result,data);
        if(req!=PAIR||result!=RESULT_OK||data==null||data.getData()==null)return;
        try{
            ByteArrayOutputStream out=new ByteArrayOutputStream();
            try(InputStream in=getContentResolver().openInputStream(data.getData())){if(in==null)throw new IOException();byte[] buffer=new byte[2048];int n;while((n=in.read(buffer))!=-1){if(out.size()+n>64000)throw new IOException();out.write(buffer,0,n);}}
            JSONObject raw=new JSONObject(out.toString("UTF-8"));Config cfg=new Config(raw);
            if(cfg.start<java.time.LocalDate.now(Config.INDIA).minusDays(366).atStartOfDay(Config.INDIA).toInstant().toEpochMilli())throw new IllegalArgumentException("Backfill limit");
            synchronized(Store.LOCK){Store store=new Store(this);if(store.read()!=null){status.setText("Disconnect existing pairing before replacing it.");return;}
                store.write(new JSONObject().put("config",raw).put("enabled",false).put("generation",UUID.randomUUID().toString()).put("through",cfg.start).put("pendingThrough",cfg.start).put("pending","").put("status","Paired; waiting for consent"));}
            consent.setChecked(false);refresh();
        }catch(Exception e){status.setText("Pairing rejected. No private configuration displayed.");}
    }
}
