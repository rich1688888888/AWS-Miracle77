package tw.miracle77.reminder;

import android.Manifest;
import android.app.*;
import android.content.*;
import android.content.pm.PackageManager;
import android.location.*;
import android.os.*;
import android.widget.*;
import java.net.*;
import java.io.*;
import java.util.*;
import org.json.*;

public class MainActivity extends Activity {
    private TextView status;
    private boolean pendingStart;
    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        LinearLayout layout=new LinearLayout(this); layout.setOrientation(1); layout.setPadding(32,48,32,32);
        TextView title=new TextView(this); title.setText("奇蹟77｜背景提醒測試版"); title.setTextSize(24); layout.addView(title);
        TextView note=new TextView(this); note.setText("先在此頁啟動，即可切到其他 App 或鎖屏；通知列會持續顯示定位狀態。僅處理免費核心科技執法。位置只在手機內計算，不上傳、不保存。\n\n250 公尺前方、GPS 精度 30 公尺內、速度至少 9 km/h，且官方明確方向吻合才發聲。平行道路、匝道仍可能誤判；不是導航。資料未完整收齊。\n\n單次最多 4 小時。結束請按停止；強制關閉、移除工作或系統終止後須手動重啟。\n"); layout.addView(note);
        Button start=new Button(this); start.setText("下載資料並開始背景提醒"); start.setOnClickListener(v->authorize()); layout.addView(start);
        Button stop=new Button(this); stop.setText("停止定位與提醒"); stop.setOnClickListener(v->{stopService(new Intent(this,ReminderService.class));status.setText("已停止");}); layout.addView(stop);
        status=new TextView(this); status.setText("尚未啟動；請先確認手機已開啟精確定位與通知。"); layout.addView(status);
        Button web=new Button(this); web.setText("開啟網站地圖"); web.setOnClickListener(v->startActivity(new Intent(Intent.ACTION_VIEW,android.net.Uri.parse("https://miracle77-web.s3.us-east-1.amazonaws.com/map.html"))));layout.addView(web);
        ScrollView scroll=new ScrollView(this);scroll.addView(layout);setContentView(scroll);
    }
    private void authorize() {
        if(checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION)!=PackageManager.PERMISSION_GRANTED ||
            (Build.VERSION.SDK_INT>=33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)!=PackageManager.PERMISSION_GRANTED)) {
            pendingStart=true;
            requestPermissions(Build.VERSION.SDK_INT>=33 ? new String[]{Manifest.permission.ACCESS_FINE_LOCATION,Manifest.permission.ACCESS_COARSE_LOCATION,Manifest.permission.POST_NOTIFICATIONS} : new String[]{Manifest.permission.ACCESS_FINE_LOCATION,Manifest.permission.ACCESS_COARSE_LOCATION},77);
        } else start();
    }
    private void start() {
        if(!((LocationManager)getSystemService(LOCATION_SERVICE)).isProviderEnabled(LocationManager.GPS_PROVIDER)){status.setText("請先開啟手機 GPS 精確定位，再按開始。");return;}
        startForegroundService(new Intent(this,ReminderService.class));status.setText("已啟動；請查看通知列的資料載入與定位狀態。");
    }
    @Override public void onRequestPermissionsResult(int code,String[] permissions,int[] grants) {
        super.onRequestPermissionsResult(code,permissions,grants);
        if(code==77 && pendingStart){pendingStart=false;
            if(checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION)==PackageManager.PERMISSION_GRANTED && (Build.VERSION.SDK_INT<33 || checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)==PackageManager.PERMISSION_GRANTED))start();
            else status.setText("未授予精確定位或通知，提醒未啟動。");}
    }

    public static class ReminderService extends Service implements LocationListener {
        private LocationManager locations;
        private NotificationManager notices;
        private volatile boolean running;
        private final List<JSONObject> points=new ArrayList<>();
        private final Map<String,Long> alerted=new HashMap<>();
        private final Handler main=new Handler(Looper.getMainLooper());
        private static final String API="https://l2thp552lo6l5l5smr3gqfhdqe0mohmf.lambda-url.us-east-1.on.aws/";
        public IBinder onBind(Intent intent){return null;}
        private PendingIntent stopIntent(){return PendingIntent.getService(this,1,new Intent(this,ReminderService.class).setAction("STOP"),PendingIntent.FLAG_IMMUTABLE|PendingIntent.FLAG_UPDATE_CURRENT);}
        private Notification notice(String text) {
            PendingIntent open=PendingIntent.getActivity(this,0,new Intent(this,MainActivity.class),PendingIntent.FLAG_IMMUTABLE);
            return new Notification.Builder(this,"tracking").setSmallIcon(android.R.drawable.ic_menu_mylocation).setContentTitle("奇蹟77 背景提醒").setContentText(text).setStyle(new Notification.BigTextStyle().bigText(text)).setOngoing(true).setContentIntent(open).addAction(new Notification.Action.Builder(null,"停止",stopIntent()).build()).build();
        }
        @Override public int onStartCommand(Intent intent,int flags,int id) {
            if(intent!=null && "STOP".equals(intent.getAction())){stopSelf();return START_NOT_STICKY;}
            if(running)return START_NOT_STICKY;
            notices=(NotificationManager)getSystemService(NOTIFICATION_SERVICE);
            notices.createNotificationChannel(new NotificationChannel("tracking","背景定位狀態",NotificationManager.IMPORTANCE_LOW));
            notices.createNotificationChannel(new NotificationChannel("alerts","前方科技執法提醒",NotificationManager.IMPORTANCE_HIGH));
            startForeground(77,notice("下載官方已收錄資料中；尚未開始定位"));running=true;
            main.postDelayed(()->stopSelf(),4*60*60*1000L);
            new Thread(()->load()).start();return START_NOT_STICKY;
        }
        private void load() {
            HttpURLConnection connection=null;
            try {
                connection=(HttpURLConnection)new URL(API).openConnection();connection.setConnectTimeout(15000);connection.setReadTimeout(25000);
                if(connection.getResponseCode()!=200)throw new IOException("雲端資料暫時無法讀取");
                ByteArrayOutputStream output=new ByteArrayOutputStream();
                try(InputStream input=connection.getInputStream()){byte[] buffer=new byte[8192];int size;while((size=input.read(buffer))!=-1){output.write(buffer,0,size);if(output.size()>5000000)throw new IOException("資料大小異常");}}
                JSONArray all=new JSONArray(output.toString("UTF-8"));List<JSONObject> accepted=new ArrayList<>();
                for(int i=0;i<all.length();i++){JSONObject p=all.getJSONObject(i);String type=p.optString("type"),state=p.optString("operational_status");
                    double lat=p.optDouble("latitude",0),lon=p.optDouble("longitude",0);
                    if("verified".equals(p.optString("coordinate_status")) && !"group".equals(p.optString("record_role")) && "Point".equals(p.optString("geometry_type","Point")) && !"planned".equals(state) && !"announcement_only".equals(state) && !(type.contains("測速")&&!type.contains("多功能")&&!type.contains("租賃")) && lat>=21 && lat<=27 && lon>=118 && lon<=123)accepted.add(p);}
                if(accepted.isEmpty())throw new IOException("有效核心資料為空");
                main.post(()->{if(!running)return;points.addAll(accepted);beginLocation();});
            } catch(Exception error){main.post(()->{if(running){notices.notify(78,new Notification.Builder(this,"alerts").setSmallIcon(android.R.drawable.ic_dialog_alert).setContentTitle("背景提醒未啟動").setContentText("下載資料失敗，請回到 App 重試。").build());stopSelf();}});}
            finally{if(connection!=null)connection.disconnect();}
        }
        private void beginLocation(){
            try{locations=(LocationManager)getSystemService(LOCATION_SERVICE);locations.requestLocationUpdates(LocationManager.GPS_PROVIDER,3000,5,this);notices.notify(77,notice("已載入 "+points.size()+" 處核心點位，等待 GPS；可鎖屏使用"));}
            catch(SecurityException error){stopSelf();}
        }
        private static Double explicitHeading(String value){
            String[] names={"北","東北","東","東南","南","西南","西","西北"};String text=value.replace(" ","").replaceFirst("^[由自]","");
            for(int i=0;i<8;i++)for(String sep:new String[]{"往","向"})if(text.equals(names[(i+4)%8]+sep+names[i]))return i*45.0;
            return null;
        }
        private static double angle(double a,double b){return Math.abs(((a-b+540)%360)-180);}
        @Override public void onLocationChanged(Location here){
            if(!running)return;
            if(!here.hasAccuracy()||here.getAccuracy()>30||!here.hasBearing()||!here.hasSpeed()||here.getSpeed()<2.5||SystemClock.elapsedRealtimeNanos()-here.getElapsedRealtimeNanos()>15000000000L){notices.notify(77,notice("等待可靠行進方向與精確定位；方向不明或靜止時不發聲"));return;}
            int candidates=0;JSONObject nearest=null;float nearestDistance=Float.MAX_VALUE;
            for(JSONObject p:points){Location target=new Location("dataset");target.setLatitude(p.optDouble("latitude"));target.setLongitude(p.optDouble("longitude"));float d=here.distanceTo(target);if(d>250)continue;candidates++;
                Double travel=explicitHeading(p.optString("direction"));double delta=angle(here.getBearing(),here.bearingTo(target));
                if(travel!=null&&delta<=45&&d*Math.abs(Math.sin(Math.toRadians(delta)))<=25&&angle(travel,here.getBearing())<=60&&d<nearestDistance){nearest=p;nearestDistance=d;}}
            notices.notify(77,notice("定位中｜250 公尺內 "+candidates+" 處候選；GPS 精度 "+Math.round(here.getAccuracy())+" m"));
            if(nearest!=null){String key=nearest.optString("id",nearest.optString("location"));long now=SystemClock.elapsedRealtime();if(!alerted.containsKey(key)||now-alerted.get(key)>600000){alerted.put(key,now);String text=nearest.optString("location")+"，約 "+Math.round(nearestDistance)+" 公尺。方向吻合，仍請確認現場道路。";notices.notify(79,new Notification.Builder(this,"alerts").setSmallIcon(android.R.drawable.ic_dialog_map).setContentTitle("前方科技執法候選").setContentText(text).setStyle(new Notification.BigTextStyle().bigText(text)).setAutoCancel(true).build());}}
        }
        @Override public void onProviderDisabled(String provider){notices.notify(77,notice("GPS 已關閉，提醒暫停；請開啟定位或停止服務"));}
        @Override public void onProviderEnabled(String provider){}
        @Override public void onStatusChanged(String provider,int status,Bundle extras){}
        @Override public void onDestroy(){running=false;main.removeCallbacksAndMessages(null);if(locations!=null)locations.removeUpdates(this);points.clear();alerted.clear();stopForeground(true);super.onDestroy();}
    }
}
