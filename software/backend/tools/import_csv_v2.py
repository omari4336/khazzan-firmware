"""Explicit offline CSV V2 import; original CSV and firmware route/cursors never modified.

Dry-run by default. Tokens only from private KHAZZAN_DEVICE_TOKEN environment.
No field or calibration data is automatically assigned to a device.
"""
import argparse,csv,hashlib,io,json,math,os,re,ssl
from datetime import datetime,timedelta,timezone
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request,build_opener,HTTPSHandler,HTTPRedirectHandler
HEADER=['schema_version','sample','timestamp','echo_us','raw_distance_cm','distance_cm','ultrasonic_status','rtc_status','heap_bytes']
OFFSET_CM=2.274955
MAX_MM=6022.74955
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        raise ValueError('Redirect refused; device token must not change destination')
def parse_csv(data:bytes,start:datetime,end:datetime):
    text=data.decode('utf-8-sig');reader=csv.DictReader(io.StringIO(text))
    if reader.fieldnames!=HEADER:raise ValueError('CSV V2 header mismatch')
    records=[];skipped=[];seen=set()
    for number,row in enumerate(reader,2):
        if None in row or any(v is None for v in row.values()) or row['schema_version']!='2':raise ValueError(f'Malformed CSV row {number}')
        if row['ultrasonic_status']!='OK' or row['rtc_status']!='OK':
            skipped.append({'line':number,'reason':'invalid sensor/RTC status; retained locally'});continue
        ts=datetime.strptime(row['timestamp'],'%Y-%m-%d %H:%M:%S').replace(tzinfo=timezone(timedelta(hours=3)))
        if not start<=ts<=end:skipped.append({'line':number,'reason':'outside explicitly approved time window'});continue
        echo=float(row['echo_us']);raw=float(row['raw_distance_cm']);corrected=float(row['distance_cm'])
        if not all(math.isfinite(x) for x in (echo,raw,corrected)) or echo<=0 or echo>70000 or not echo.is_integer():raise ValueError(f'Invalid numbers at row {number}')
        if abs(raw-echo*0.0343/2)>0.0001 or abs(corrected-raw-OFFSET_CM)>0.0001:raise ValueError(f'Frozen calibration/echo mismatch row {number}')
        if not 2<=raw<=600 or not 0<=corrected*10<=MAX_MM:raise ValueError(f'Engineering envelope mismatch row {number}')
        if ts in seen:raise ValueError(f'Duplicate timestamp inside source CSV row {number}; manual review required')
        seen.add(ts);records.append({'ts':ts.isoformat(),'distance_mm':corrected*10})
    return records,skipped
def zoned(value):
    d=datetime.fromisoformat(value)
    if d.tzinfo is None:raise argparse.ArgumentTypeError('Explicit timezone offset required')
    return d
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('csv',type=Path);p.add_argument('--expected-sha256',required=True);p.add_argument('--device-uid',required=True)
    p.add_argument('--from',dest='start',required=True,type=zoned);p.add_argument('--until',required=True,type=zoned)
    p.add_argument('--api-origin');p.add_argument('--apply',action='store_true');p.add_argument('--confirm-device-mapping',action='store_true')
    a=p.parse_args();data=a.csv.read_bytes();digest=hashlib.sha256(data).hexdigest()
    if digest.lower()!=a.expected_sha256.lower():raise ValueError('Source SHA-256 mismatch')
    if not re.fullmatch(r'[A-Za-z0-9_.:\-]{3,64}',a.device_uid) or a.start>a.until:raise ValueError('Invalid identity/time window')
    records,skipped=parse_csv(data,a.start,a.until)
    report={'mode':'DRY_RUN','source_sha256':digest,'candidate_records':len(records),'skipped':skipped,'accepted':0,'duplicates':0,'rejected':0}
    if a.apply:
        if not a.confirm_device_mapping:raise ValueError('Explicit device/source ownership mapping confirmation required')
        u=urlsplit(a.api_origin or '')
        if u.scheme!='https' or not u.hostname or u.username or u.password or u.path not in ('','/') or u.query or u.fragment:raise ValueError('Verified HTTPS API origin required')
        token=os.environ.get('KHAZZAN_DEVICE_TOKEN')
        if not token or not re.fullmatch(r'[A-Za-z0-9_\-]{16,128}',token):raise ValueError('Private device token required')
        report['mode']='APPLY'
        for item in records:
            if hashlib.sha256(a.csv.read_bytes()).hexdigest()!=digest:raise ValueError('Source changed; stopped')
            request=Request(a.api_origin.rstrip('/')+'/api/v1/devices/readings',data=json.dumps({'device_uid':a.device_uid,'readings':[item]}).encode(),headers={'Content-Type':'application/json','X-Device-Token':token},method='POST')
            with build_opener(HTTPSHandler(context=ssl.create_default_context()),NoRedirect()).open(request,timeout=15) as response:
                body=response.read(513)
                if len(body)>512:raise ValueError('Oversize acknowledgement')
                ack=json.loads(body)
                if response.status!=200 or ack.get('rejected')!=0 or ack.get('errors')!=[] or (ack.get('accepted'),ack.get('duplicates')) not in ((1,0),(0,1)):raise ValueError('Non-acknowledged row; stopped, replay remains idempotent')
            report['accepted']+=ack['accepted'];report['duplicates']+=ack['duplicates']
    if hashlib.sha256(a.csv.read_bytes()).hexdigest()!=digest:raise ValueError('Source changed')
    print(json.dumps(report,indent=2))
if __name__=='__main__':
    try:main()
    except Exception:raise SystemExit('IMPORT_STOPPED: verify source hash, statuses, identity, geometry, time window and sanitized server response privately. Credentials not printed.')
