#pragma once
#include <cstddef>
#include <cstdint>
namespace collection_policy {
constexpr bool due(uint32_t now, uint32_t since, uint32_t interval) { return uint32_t(now-since)>=interval; }
constexpr bool acknowledge(int code,int accepted,int duplicates,int rejected,bool noErrors) {
    return code==200 && rejected==0 && noErrors &&
        ((accepted==1 && duplicates==0)||(accepted==0 && duplicates==1));
}
constexpr uint32_t backoff(uint8_t failures) {
    return failures>=8 ? 900000U : (failures>=6 ? 60000U : (2000U<<failures));
}
constexpr uint32_t crc(const char* bytes,size_t count) {
    uint32_t result=0xffffffffU;
    for(size_t i=0;i<count;++i){result^=uint8_t(bytes[i]);for(unsigned b=0;b<8;++b)result=(result>>1)^(0xedb88320U & (0U-(result&1)));}
    return ~result;
}
struct Checkpoint { uint32_t magic,generation,offset,rowCrc,checksum; };
constexpr uint32_t magic=0x4b435131;
constexpr uint32_t checksum(const Checkpoint& cp) {
    const uint32_t words[]={cp.magic,cp.generation,cp.offset,cp.rowCrc};char bytes[16]{};
    for(unsigned i=0;i<4;++i)for(unsigned b=0;b<4;++b)bytes[4*i+b]=char(words[i]>>(8*b));
    return crc(bytes,sizeof(bytes));
}
constexpr bool intact(const Checkpoint& cp){return cp.magic==magic && cp.generation!=0 && cp.checksum==checksum(cp);}
constexpr Checkpoint seal(uint32_t generation,uint32_t offset,uint32_t rowCrc){Checkpoint cp{magic,generation,offset,rowCrc,0};cp.checksum=checksum(cp);return cp;}
constexpr Checkpoint prefer(const Checkpoint& a,const Checkpoint& b){return intact(b)&&(!intact(a)||int32_t(b.generation-a.generation)>0) ? b:a;}
}
