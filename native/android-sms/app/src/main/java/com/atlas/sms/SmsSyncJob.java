package com.atlas.sms;

import android.app.job.*;
import android.content.*;
import org.json.JSONObject;
import java.util.concurrent.atomic.AtomicBoolean;

public final class SmsSyncJob extends JobService {
    static final int JOB=7130, ONCE=7131;
    private static final AtomicBoolean BUSY=new AtomicBoolean(false);
    private volatile boolean stopped;
    static void schedule(Context c){
        JobScheduler s=c.getSystemService(JobScheduler.class);
        ComponentName component=new ComponentName(c,SmsSyncJob.class);
        if(s.schedule(new JobInfo.Builder(JOB,component).setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY).setPersisted(true).setPeriodic(15*60*1000L).build())!=JobScheduler.RESULT_SUCCESS)throw new IllegalStateException("Background scheduling unavailable");
        s.schedule(new JobInfo.Builder(ONCE,component).setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY).setBackoffCriteria(30000,JobInfo.BACKOFF_POLICY_EXPONENTIAL).build());
    }
    static void cancel(Context c){JobScheduler s=c.getSystemService(JobScheduler.class);s.cancel(JOB);s.cancel(ONCE);}
    @Override public boolean onStartJob(JobParameters p){
        if(!BUSY.compareAndSet(false,true))return false;
        stopped=false;
        new Thread(()->{
            boolean retry=false;
            try{Sync.run(this,()->!stopped);}
            catch(Exception e){
                retry=!stopped&&Sync.allowed(this);
                try{synchronized(Store.LOCK){Store s=new Store(this);JSONObject j=s.read();if(j!=null&&j.getBoolean("enabled")){j.put("status",Sync.allowed(this)?"Waiting for source, permissioned receiver or retry":"SMS permission unavailable");s.write(j);}}}catch(Exception ignored){}
            }finally{BUSY.set(false);if(!stopped)jobFinished(p,retry);}
        },"atlas-sms-sync").start();
        return true;
    }
    @Override public boolean onStopJob(JobParameters p){stopped=true;return Sync.allowed(this);}
}
