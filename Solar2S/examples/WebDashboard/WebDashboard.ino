/*
  WebDashboard - a live battery page served by the ESP32 over Wi-Fi.

  Fill in your Wi-Fi name and password, upload, then open the IP address
  printed in the Serial Monitor in any browser on the same network.

    http://<ip>/        -> dashboard page (refreshes itself every 2 s)
    http://<ip>/api     -> the same data as JSON, for Home Assistant, Node-RED, etc.
*/
#include <WiFi.h>
#include <WebServer.h>
#include <Solar2S.h>

const char *WIFI_SSID = "your-network";
const char *WIFI_PASS = "your-password";

Solar2S battery;
WebServer server(80);

// The page is plain HTML + a few lines of JavaScript that poll /api.
const char PAGE[] PROGMEM = R"HTML(
<!doctype html><html><head><meta name=viewport content="width=device-width,initial-scale=1">
<title>Solar 2S</title><style>
body{font-family:system-ui,sans-serif;max-width:420px;margin:24px auto;padding:0 12px;color:#222}
.big{font-size:56px;font-weight:700;margin:0}.bar{height:18px;background:#eee;border-radius:9px;overflow:hidden}
.fill{height:100%;background:#2e9b4f;transition:width .5s}td{padding:4px 8px}td:first-child{color:#666}
</style></head><body>
<h2>Solar 2S battery</h2><p class=big id=soc>--</p><div class=bar><div class=fill id=fill style="width:0"></div></div>
<table id=t></table>
<script>
const rows=[['state','State'],['pack_v','Pack (V)'],['current_ma','Current (mA)'],['remaining_mah','Remaining (mAh)'],
 ['full_mah','Full (mAh)'],['time_to_empty','Time to empty'],['time_to_full','Time to full'],['temp_c','Temperature (C)'],
 ['cycles','Cycles'],['health_pct','Health (%)'],['output_on','5 V output'],
 ['solar_w','Solar (W)'],['solar_v','Panel (V)'],['solar_today_wh','Solar today (Wh)'],['solar_peak_w','Solar peak today (W)'],
 ['sun_min','Sun today (min)'],['solar_yesterday_wh','Solar yesterday (Wh)'],['load_w','Load (W, est.)']];
const liveSolar=new Set(['solar_w','solar_v','load_w']);
async function tick(){try{const d=await (await fetch('/api')).json();
 soc.textContent=d.soc_pct.toFixed(1)+' %';fill.style.width=d.soc_pct+'%';
 t.innerHTML=rows.map(([k,l])=>`<tr><td>${l}</td><td>${!d.solar_valid&&liveSolar.has(k)?'--':d[k]}</td></tr>`).join('');}catch(e){}}
tick();setInterval(tick,2000);
</script></body></html>)HTML";

void handleApi() {
  battery.update();
  const Solar2SReading &r = battery.reading();
  char tte[16], ttf[16], json[900];
  Solar2S::formatDuration(r.timeToEmpty_s, tte, sizeof tte);
  Solar2S::formatDuration(r.timeToFull_s, ttf, sizeof ttf);
  snprintf(json, sizeof json,
           "{\"valid\":%s,\"soc_pct\":%.1f,\"pack_v\":%.3f,\"cell_v\":%.3f,\"current_ma\":%.0f,"
           "\"remaining_mah\":%.0f,\"full_mah\":%.0f,\"time_to_empty\":\"%s\",\"time_to_full\":\"%s\","
           "\"tte_s\":%ld,\"ttf_s\":%ld,\"temp_c\":%.1f,\"cycles\":%.2f,\"health_pct\":%.0f,"
           "\"state\":\"%s\",\"output_on\":%s,\"alerts\":%u,"
           "\"solar_present\":%s,\"solar_valid\":%s,\"solar_v\":%.2f,\"solar_ma\":%.0f,\"solar_w\":%.2f,\"solar_today_wh\":%.2f,"
           "\"solar_peak_w\":%.2f,\"sun_min\":%.0f,\"solar_yesterday_wh\":%.2f,\"solar_lifetime_wh\":%.1f,\"load_w\":%.2f}",
           r.valid ? "true" : "false", r.soc_pct, r.packVoltage_V, r.cellVoltage_V, r.avgCurrent_mA,
           r.remaining_mAh, r.fullCapacity_mAh, tte, ttf, (long)r.timeToEmpty_s, (long)r.timeToFull_s,
           r.temperature_C, r.cycles, r.health_pct, Solar2S::stateName(r.state),
           battery.outputLikelyOn() ? "true" : "false", r.alerts,
           r.solar.present ? "true" : "false", r.solar.valid ? "true" : "false",
           r.solar.panelVoltage_V, r.solar.panelCurrent_mA, r.solar.panelPower_W,
           r.solar.todayEnergy_Wh, r.solar.todayPeakPower_W, r.solar.todaySunMinutes, r.solar.yesterdayEnergy_Wh,
           r.solar.lifetimeEnergy_Wh, r.solar.loadPower_W);
  server.send(200, "application/json", json);
}

void setup() {
  Serial.begin(115200);
  Solar2SConfig cfg;
  cfg.cellCapacity_mAh = 3000;   // <-- your cell capacity
  if (!battery.begin(Wire, 21, 22, cfg)) Serial.println("Fuel gauge not found (page will show invalid data)");

  WiFi.begin(WIFI_SSID, WIFI_PASS);
  Serial.print("Connecting to Wi-Fi");
  while (WiFi.status() != WL_CONNECTED) { delay(500); Serial.print('.'); }
  Serial.printf("\nOpen http://%s/\n", WiFi.localIP().toString().c_str());

  server.on("/", [] { server.send_P(200, "text/html", PAGE); });
  server.on("/api", handleApi);
  server.begin();
}

void loop() {
  server.handleClient();
  static uint32_t last = 0;               // keep solar energy counting between page loads
  if (millis() - last >= 2000) { last = millis(); battery.update(); }
}
