#include "UltrasonicSensor.h"
#include "EchoCapture.h"
#include "DeliveryPolicy.h"
namespace preserved_calibration_checks {
#include "../../test/test_calibration.cpp"
}
namespace preserved_echo_checks {
#include "../../test/test_echo_capture.cpp"
}
namespace delivery_checks {
using namespace collection_policy;
constexpr bool exhaustiveAcks(){
    for(int a=-1;a<=2;++a)for(int d=-1;d<=2;++d)for(int r=-1;r<=2;++r){
        const bool expected=r==0&&((a==1&&d==0)||(a==0&&d==1));
        if(acknowledge(200,a,d,r,true)!=expected)return false;
        if(acknowledge(200,a,d,r,false))return false;
        if(acknowledge(401,a,d,r,true)||acknowledge(500,a,d,r,true)||acknowledge(0,a,d,r,true))return false;
    }return true;
}
static_assert(exhaustiveAcks(),"Only accepted1/duplicate1 with zero rejected/errors may advance checkpoint");
static_assert(due(1234,1234U-300000U,300000),"First sample must run immediately");
static_assert(!due(299999,0,300000)&&due(300000,0,300000),"Later samples must wait300seconds");
static_assert(due(20,0xfffffff0U,30),"millis wrap must not stop collection/retries");
static_assert(backoff(1)==4000 && backoff(7)==60000 && backoff(8)==900000,"Retry limits changed");
static_assert(crc("123456789",9)==0xcbf43926U,"CRC32 implementation incorrect");
static_assert(sizeof(Checkpoint)==20,"Unexpected checkpoint layout");
constexpr auto first=seal(1,200,100),second=seal(2,400,200);
constexpr Checkpoint torn{magic,2,401,200,second.checksum};
static_assert(intact(first)&&intact(second)&&!intact(torn),"Torn checkpoint not rejected");
static_assert(prefer(first,second).offset==400,"Newest durable checkpoint not selected");
static_assert(prefer(first,torn).offset==200,"Torn checkpoint must fall back to older slot");
static_assert(!acknowledge(200,0,0,1,true),"Rejected reading must never count as delivery");
}
