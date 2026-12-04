#include "Delivery.h"
#include "DeliveryPolicy.h"
#include <cJSON.h>
#include <SD.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include <Preferences.h>
#include <RTClib.h>
#include "config.h"
#include "Calibration.h"
#include <mbedtls/sha256.h>
#include <sys/time.h>
#include <atomic>
#include <cmath>
#include <cerrno>

namespace {
constexpr char csvHeader[]="schema_version,sample,timestamp,echo_us,raw_distance_cm,distance_cm,ultrasonic_status,rtc_status,heap_bytes\n";
constexpr size_t maxLine=256;
String ssid,password,baseUrl,deviceUid,deviceToken,caPem,routeHash;
bool sdOk=false,enabled=false,allowHttp=false,clockStore=false;
std::atomic<bool> tlsClockReady{false};
uint32_t interval=300000;
Preferences clockNvs;
uint32_t lastEpoch=0;
QueueHandle_t requests=nullptr,results=nullptr;
struct Job { char payload[384];char csv[64];uint32_t endOffset,rowCrc,generation; };
struct Result { Job job;bool ack;int http,accepted,duplicates,rejected; };
Job active{};
bool inFlight=false;
uint8_t failures=0;
uint32_t retrySince=0,retryWait=0,lastScan=0;
File directory;

struct JsonDoc {
    cJSON* root=nullptr;
    JsonDoc(const char* text,size_t length){
        root=cJSON_ParseWithLengthOpts(text,length+1,nullptr,1);
        if(!cJSON_IsObject(root)){cJSON_Delete(root);root=nullptr;return;}
        for(cJSON* a=root->child;a;a=a->next)for(cJSON* b=a->next;b;b=b->next)
            if(a->string && b->string && strcmp(a->string,b->string)==0){cJSON_Delete(root);root=nullptr;return;}
    }
    ~JsonDoc(){cJSON_Delete(root);}
    JsonDoc(const JsonDoc&)=delete;JsonDoc& operator=(const JsonDoc&)=delete;
};
String jsonString(cJSON* root,const char* key){cJSON* item=cJSON_GetObjectItemCaseSensitive(root,key);return cJSON_IsString(item)&&item->valuestring ? String(item->valuestring):String();}
bool jsonInt(cJSON* item){return cJSON_IsNumber(item)&&std::isfinite(item->valuedouble)&&item->valuedouble==static_cast<double>(item->valueint);}
bool safeToken(const String& s) {
    if(s.length()<16 || s.length()>128)return false;
    for(size_t i=0;i<s.length();++i)if(!isalnum(static_cast<unsigned char>(s[i])) && s[i]!='_' && s[i]!='-')return false;
    return true;
}
bool validUid(const String& s) {
    if(s.length()<3 || s.length()>64)return false;
    for(size_t i=0;i<s.length();++i)if(!isalnum(static_cast<unsigned char>(s[i])) && s[i]!='_' && s[i]!='-' && s[i]!=':' && s[i]!='.')return false;
    return true;
}
bool privateHttp(const String& url) {
    if(!url.startsWith("http://"))return false;
    String authority=url.substring(7);const int slash=authority.indexOf('/');if(slash>=0)authority=authority.substring(0,slash);
    const int colon=authority.indexOf(':');if(colon>=0){String port=authority.substring(colon+1);if(!port.length())return false;for(size_t i=0;i<port.length();++i)if(!isdigit(port[i]))return false;const long n=port.toInt();if(n<1||n>65535)return false;authority=authority.substring(0,colon);}
    IPAddress ip;if(!ip.fromString(authority))return false;
    return ip[0]==10 || (ip[0]==172 && ip[1]>=16 && ip[1]<=31) || (ip[0]==192 && ip[1]==168);
}
String sibling(const String& csv,const char* suffix) { return csv.substring(0,csv.length()-4)+suffix; }
bool writeNew(const String& path,const String& value) {
    if(SD.exists(path))return false;
    File f=SD.open(path,FILE_WRITE);if(!f)return false;
    const size_t n=f.print(value);f.flush();bool good=n==value.length() && !f.getWriteError();f.close();
    File check=SD.open(path,FILE_READ);good=good && check && check.size()==value.length();
    for(size_t i=0;good && i<value.length();++i)good=check.read()==uint8_t(value[i]);
    check.close();return good;
}
uint32_t checkpointCrc(const collection_policy::Checkpoint& cp) {
    return collection_policy::checksum(cp);
}
bool lastRowMatches(File& csv,const collection_policy::Checkpoint& cp) {
    if(cp.offset<strlen(csvHeader)||cp.offset>csv.size())return false;
    const uint32_t begin=cp.offset>maxLine ? cp.offset-maxLine : 0;
    if(!csv.seek(begin))return false;
    String tail;tail.reserve(maxLine);
    for(uint32_t i=begin;i<cp.offset;++i){int c=csv.read();if(c<0)return false;tail+=char(c);}
    if(!tail.endsWith("\n"))return false;
    int line=tail.lastIndexOf('\n',tail.length()-2);String row=tail.substring(line+1);
    return collection_policy::crc(row.c_str(),row.length())==cp.rowCrc;
}
collection_policy::Checkpoint loadCheckpoint(const String& path,File& csv) {
    collection_policy::Checkpoint best{collection_policy::magic,0,uint32_t(strlen(csvHeader)),0,0};
    File state=SD.open(sibling(path,".cur"),FILE_READ);
    if(state){for(unsigned slot=0;slot<2;++slot){collection_policy::Checkpoint cp{};if(!state.seek(slot*sizeof(cp)) || state.read(reinterpret_cast<uint8_t*>(&cp),sizeof(cp))!=sizeof(cp))continue;
        if(collection_policy::intact(cp) && lastRowMatches(csv,cp))best=collection_policy::prefer(best,cp);}
        state.close();}
    return best;
}
bool commit(const Job& job) {
    const String path=sibling(job.csv,".cur");
    const bool exists=SD.exists(path);
    File state=SD.open(path,exists ? "r+":"w+");if(!state)return false;
    if(state.size()<2*sizeof(collection_policy::Checkpoint)){
        const uint8_t zero=0;const size_t present=state.size();if(!state.seek(present)){state.close();return false;}
        for(size_t i=present;i<2*sizeof(collection_policy::Checkpoint);++i){if(state.write(&zero,1)!=1){state.close();return false;}}
        state.flush();
    }
    collection_policy::Checkpoint cp{collection_policy::magic,job.generation+1,job.endOffset,job.rowCrc,0};
    if(!cp.generation)cp.generation=1;
    cp.checksum=checkpointCrc(cp);
    const uint32_t offset=(cp.generation&1)*sizeof(cp);
    bool good=state.seek(offset) && state.write(reinterpret_cast<const uint8_t*>(&cp),sizeof(cp))==sizeof(cp);
    state.flush();good=good && !state.getWriteError();state.close();
    state=SD.open(path,FILE_READ);collection_policy::Checkpoint check{};
    good=good && state && state.seek(offset) && state.read(reinterpret_cast<uint8_t*>(&check),sizeof(check))==sizeof(check) && memcmp(&check,&cp,sizeof(cp))==0;state.close();
    return good;
}
bool number(const String& text,double& value) {
    if(!text.length())return false;
    char* end=nullptr;errno=0;value=strtod(text.c_str(),&end);
    return errno==0 && end && *end=='\0' && std::isfinite(value);
}
enum class RowKind { Send,LocalOnly,Malformed };
RowKind makePayload(const String& row,Job& job) {
    String fields[9];unsigned part=0;
    for(size_t i=0;i<row.length();++i){const char c=row[i];if(c=='\n')break;if(c==','){if(++part>=9)return RowKind::Malformed;}else fields[part]+=c;}
    if(part!=8 || fields[0]!="2")return RowKind::Malformed;
    if(fields[6]!="OK" || fields[7]!="OK")return RowKind::LocalOnly;
    if(fields[2].length()!=19 || fields[2][10]!=' ')return RowKind::Malformed;
    int y,m,d,h,mi,s;char extra;
    if(sscanf(fields[2].c_str(),"%d-%d-%d %d:%d:%d%c",&y,&m,&d,&h,&mi,&s,&extra)!=6)return RowKind::Malformed;
    if(y<2020||y>2099||m<1||m>12||d<1||d>31||h<0||h>23||mi<0||mi>59||s<0||s>59)return RowKind::Malformed;
    if(!DateTime(y,m,d,h,mi,s).isValid())return RowKind::Malformed;
    double raw,corrected,echo;
    if(!number(fields[3],echo)||echo<=0||echo>70000||echo!=floor(echo)||!number(fields[4],raw)||!number(fields[5],corrected))return RowKind::Malformed;
    // Validate an immutable CSV row; never replace its stored corrected value.
    const float expectedRaw=static_cast<float>(echo)*config::soundSpeedCmPerUs/2.0f;
    if(std::fabs(raw-expectedRaw)>0.0001 || std::fabs((corrected-raw)-calibration::ultrasonicOffsetCm)>0.0001)return RowKind::Malformed;
    const double mm=corrected*10.0; // Frozen correction was already applied by driver. Do not add it again.
    if(raw<2 || raw>600 || mm<0 || mm>6022.74955)return RowKind::LocalOnly;
    String stamp=fields[2];stamp.setCharAt(10,'T');stamp+="+03:00";
    const int length=snprintf(job.payload,sizeof(job.payload),
        "{\"device_uid\":\"%s\",\"readings\":[{\"ts\":\"%s\",\"distance_mm\":%.6f}]}",deviceUid.c_str(),stamp.c_str(),mm);
    return length>0 && static_cast<size_t>(length)<sizeof(job.payload) ? RowKind::Send : RowKind::Malformed;
}
class ResponseBuffer : public Stream {
public:
    char bytes[513]{};size_t used=0;bool overflow=false;
    size_t write(uint8_t value) override {if(used>=512){overflow=true;return 0;}bytes[used++]=char(value);bytes[used]='\0';return 1;}
    using Print::write;
    int available() override{return 0;}int read() override{return -1;}int peek() override{return -1;}void flush() override{}
};
bool transmit(const Job& job,int& code,int& acceptedCount,int& duplicateCount,int& rejectedCount) {
    WiFiClient plain;WiFiClientSecure secure;HTTPClient http;
    http.setConnectTimeout(3000);http.setTimeout(4000);http.setReuse(false);http.setFollowRedirects(HTTPC_DISABLE_FOLLOW_REDIRECTS);http.useHTTP10(true);
    bool ready=false;
    if(baseUrl.startsWith("https://")){
        if(!tlsClockReady.load())return false;
        secure.setCACert(caPem.c_str());secure.setHandshakeTimeout(5);ready=http.begin(secure,baseUrl+"/api/v1/devices/readings");
    }else ready=http.begin(plain,baseUrl+"/api/v1/devices/readings");
    if(!ready)return false;
    http.addHeader("Content-Type","application/json");http.addHeader("X-Device-Token",deviceToken);
    code=http.POST(String(job.payload));
    bool ack=false;
    if(code==200 && http.getSize()<=512){
        ResponseBuffer response;const int bytes=http.writeToStream(&response);
        JsonDoc parsed(response.bytes,response.used);
        if(bytes>=0 && !response.overflow && strlen(response.bytes)==response.used && parsed.root){
            cJSON* accepted=cJSON_GetObjectItemCaseSensitive(parsed.root,"accepted");
            cJSON* duplicates=cJSON_GetObjectItemCaseSensitive(parsed.root,"duplicates");
            cJSON* rejected=cJSON_GetObjectItemCaseSensitive(parsed.root,"rejected");
            cJSON* errors=cJSON_GetObjectItemCaseSensitive(parsed.root,"errors");
            if(jsonInt(accepted)&&jsonInt(duplicates)&&jsonInt(rejected)&&cJSON_IsArray(errors)){
                acceptedCount=accepted->valueint;duplicateCount=duplicates->valueint;rejectedCount=rejected->valueint;
                ack=collection_policy::acknowledge(code,acceptedCount,duplicateCount,rejectedCount,cJSON_GetArraySize(errors)==0);
            }
        }
    }
    http.end();return ack;
}
void worker(void*) {
    WiFi.persistent(false);WiFi.mode(WIFI_STA);WiFi.setAutoReconnect(true);
    uint32_t connectAt=millis()-30000;bool wasConnected=false;
    for(;;){
        const bool connected=WiFi.status()==WL_CONNECTED;
        if(connected!=wasConnected){Serial.printf("WIFI_STATE=%s\n",connected?"CONNECTED":"RECONNECTING");wasConnected=connected;}
        if(!connected){if(collection_policy::due(millis(),connectAt,30000)){WiFi.begin(ssid.c_str(),password.c_str());connectAt=millis();}vTaskDelay(pdMS_TO_TICKS(50));continue;}
        Job job;
        if(xQueueReceive(requests,&job,pdMS_TO_TICKS(50))==pdTRUE){Result result{job,false,0,-1,-1,-1};result.ack=transmit(job,result.http,result.accepted,result.duplicates,result.rejected);xQueueSend(results,&result,portMAX_DELAY);}
    }
}
}

namespace delivery {
uint32_t intervalMs(){return interval;}
void setTlsClock(uint32_t local){if(local<=10800)return;timeval tv{};tv.tv_sec=local-10800;settimeofday(&tv,nullptr);tlsClockReady.store(true);}
bool reserveTimestamp(uint32_t epoch){
    if(!clockStore || epoch<=lastEpoch)return false;
    if(clockNvs.putUInt("last_rtc",epoch)!=sizeof(uint32_t))return false;
    lastEpoch=epoch;return true;
}
void begin(bool sdAvailable) {
    sdOk=sdAvailable;clockStore=clockNvs.begin("khzc_clock",false);if(clockStore)lastEpoch=clockNvs.getUInt("last_rtc",0);
    if(!sdOk){Serial.println("NETWORK_DISABLED: SD unavailable; no volatile-only delivery");return;}
    File config=SD.open("/khazzan_network.json",FILE_READ);
    if(!config || config.size()>4096){config.close();Serial.println("NETWORK_DISABLED: missing/oversize SD configuration; local CSV continues");return;}
    const String contents=config.readString();config.close();JsonDoc doc(contents.c_str(),contents.length());
    if(!doc.root){Serial.println("NETWORK_CONFIG_FAIL: invalid JSON; no secrets printed");return;}
    cJSON* sample=cJSON_GetObjectItemCaseSensitive(doc.root,"sample_interval_ms");
    if(cJSON_IsNumber(sample)){
        const double value=sample->valuedouble;
        if(value>=2000 && value<=86400000 && value==floor(value))interval=static_cast<uint32_t>(value);
        else Serial.println("SAMPLE_INTERVAL_INVALID: using 300000ms");
    }
    ssid=jsonString(doc.root,"ssid");password=jsonString(doc.root,"wifi_password");baseUrl=jsonString(doc.root,"backend_base_url");deviceUid=jsonString(doc.root,"device_uid");deviceToken=jsonString(doc.root,"device_token");allowHttp=cJSON_IsTrue(cJSON_GetObjectItemCaseSensitive(doc.root,"allow_http_lan"));
    while(baseUrl.endsWith("/"))baseUrl.remove(baseUrl.length()-1);
    if(baseUrl.length()>256 || baseUrl.indexOf('@')>=0 || baseUrl.indexOf('?')>=0 || baseUrl.indexOf('#')>=0 || baseUrl.indexOf('\r')>=0 || baseUrl.indexOf('\n')>=0 || baseUrl.indexOf(' ')>=0 || baseUrl.indexOf('\t')>=0){Serial.println("NETWORK_CONFIG_FAIL: invalid endpoint");return;}
    bool transport=baseUrl.startsWith("https://");
    if(transport){File cert=SD.open("/khazzan_ca.pem",FILE_READ);if(cert && cert.size()<=8192)caPem=cert.readString();cert.close();transport=caPem.indexOf("-----BEGIN CERTIFICATE-----")>=0;}
    else transport=allowHttp && privateHttp(baseUrl);
    if(!transport || !validUid(deviceUid) || !safeToken(deviceToken) || !ssid.length() || ssid.length()>32 || password.length()>64){Serial.println("NETWORK_CONFIG_FAIL: endpoint/TLS/identity/WiFi invalid; local CSV continues");return;}
    uint8_t digest[32];const String identity=baseUrl+"\n"+deviceUid;
    mbedtls_sha256_ret(reinterpret_cast<const unsigned char*>(identity.c_str()),identity.length(),digest,0);
    char hex[65];for(unsigned i=0;i<32;++i)snprintf(hex+2*i,3,"%02x",digest[i]);routeHash=hex;
    requests=xQueueCreate(1,sizeof(Job));results=xQueueCreate(1,sizeof(Result));
    if(!requests||!results){Serial.println("NETWORK_INIT_FAIL: queue allocation");return;}
    enabled=xTaskCreatePinnedToCore(worker,"khazzan_net",16384,nullptr,1,nullptr,0)==pdPASS;
    Serial.println(enabled ? "NETWORK_CONFIG_OK: secrets hidden; persistent CSV replay enabled":"NETWORK_INIT_FAIL: task allocation");
}
bool bindCsv(const char* path){return writeNew(sibling(path,".route"),(routeHash.length()?routeHash:String("UNBOUND_LOCAL_ONLY"))+"\n");}
void poll() {
    if(!enabled||!sdOk)return;
    Result result;
    if(inFlight && xQueueReceive(results,&result,0)==pdTRUE){
        if(strcmp(result.job.csv,active.csv)!=0 || result.job.endOffset!=active.endOffset || result.job.rowCrc!=active.rowCrc){Serial.println("DELIVERY_IDENTITY_FAIL");enabled=false;return;}
        inFlight=false;
        if(result.ack && commit(active)){Serial.printf("DELIVERY_ACK csv=%s offset=%lu http=%d accepted=%d duplicates=%d rejected=%d\n",active.csv,(unsigned long)active.endOffset,result.http,result.accepted,result.duplicates,result.rejected);failures=0;retryWait=0;active={};}
        else {failures=failures>=8?0:failures+1;retrySince=millis();retryWait=collection_policy::backoff(failures);Serial.printf("DELIVERY_PENDING http=%d rejected=%d retry_ms=%lu checkpoint_not_advanced\n",result.http,result.rejected,(unsigned long)retryWait);}
    }
    if(inFlight || (retryWait && !collection_policy::due(millis(),retrySince,retryWait)))return;
    if(active.csv[0]){if(WiFi.status()==WL_CONNECTED && xQueueSend(requests,&active,0)==pdTRUE)inFlight=true;return;}
    if(!collection_policy::due(millis(),lastScan,25))return;
    lastScan=millis();
    if(!directory)directory=SD.open("/");
    if(!directory)return;
    File csv=directory.openNextFile();if(!csv){directory.close();return;}
    String path=csv.name();if(!path.startsWith("/"))path="/"+path;
    if(csv.isDirectory() || !path.startsWith("/kc2_") || !path.endsWith(".csv")){csv.close();return;}
    File route=SD.open(sibling(path,".route"),FILE_READ);char routeBytes[65]{};
    const bool routeValid=route && route.size()==65 && route.read(reinterpret_cast<uint8_t*>(routeBytes),64)==64 && route.read()=='\n';route.close();
    const String binding=routeValid ? String(routeBytes):String();
    if(binding!=routeHash){csv.close();return;} // Never assign historical/unbound records to a different device/server.
    bool validHeader=csv.size()>=strlen(csvHeader);
    for(size_t i=0;validHeader && i<strlen(csvHeader);++i)validHeader=csv.read()==uint8_t(csvHeader[i]);
    if(!validHeader){csv.close();Serial.println("OUTBOX_HEADER_FAIL");return;}
    auto cp=loadCheckpoint(path,csv);if(!csv.seek(cp.offset)||cp.offset>=csv.size()){csv.close();return;}
    String row;row.reserve(maxLine);bool complete=false;
    while(csv.available() && row.length()<maxLine){char c=char(csv.read());row+=c;if(c=='\n'){complete=true;break;}}
    Job job{};strlcpy(job.csv,path.c_str(),sizeof(job.csv));job.endOffset=csv.position();job.generation=cp.generation;csv.close();
    if(!complete){Serial.println("OUTBOX_INCOMPLETE_ROW: retained for review");return;}
    job.rowCrc=collection_policy::crc(row.c_str(),row.length());const RowKind kind=makePayload(row,job);
    if(kind==RowKind::Malformed){Serial.println("OUTBOX_MALFORMED_ROW: retained; no cursor advance");return;}
    if(kind==RowKind::LocalOnly){if(commit(job))Serial.printf("OUTBOX_LOCAL_ONLY_INVALID csv=%s offset=%lu\n",job.csv,(unsigned long)job.endOffset);else Serial.println("OUTBOX_CHECKPOINT_FAIL");return;}
    active=job;
    Serial.printf("DELIVERY_QUEUED csv=%s offset=%lu wifi=%s\n",job.csv,(unsigned long)job.endOffset,WiFi.status()==WL_CONNECTED?"CONNECTED":"OFFLINE");
    if(WiFi.status()==WL_CONNECTED && xQueueSend(requests,&active,0)==pdTRUE)inFlight=true;
}
}
