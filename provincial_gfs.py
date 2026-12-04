"""Provincial GFS bulletin. All diagnostics use co-temporal 0.25-degree fields."""
import calendar
import json
import math
import re
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import requests
from PIL import Image
from rasterio.features import geometry_mask
from rasterio.io import MemoryFile
from scipy.ndimage import gaussian_filter

UTC = timezone.utc
LOCAL = ZoneInfo('Asia/Tehran')
URL = 'https://nomads.ncep.noaa.gov/cgi-bin/filter_gfs_0p25.pl'
GEO = Path(__file__).with_name('qom_boundary.geojson')


def image_run(path):
    # Read the initialization label, not the valid time or the file timestamp.
    from io import BytesIO
    with Image.open(path) as im:
        im.thumbnail((1600, 1600))
        # Chart-only screenshots place Init at the upper left. If unavailable,
        # never infer the cycle from the screenshot modification time.
        crop = im.crop((0, 0, min(im.width, 780), min(im.height, 90)))
        buf = BytesIO()
        crop.resize((crop.width*2, crop.height*2)).save(buf, format='PNG')
    text = subprocess.run(['tesseract', 'stdin', 'stdout', '-l', 'eng', '--psm', '6'],
                          input=buf.getvalue(), capture_output=True, timeout=10).stdout.decode(errors='replace')
    m = re.search(r'Init\s*[:;.]?\s*(00|06|12|18)\s*z\s+([A-Za-z]{3})\.?\s+(\d{1,2})\s*,?\s*(20\d\d)', text, re.I)
    if m:
        return datetime(int(m[4]), list(calendar.month_abbr).index(m[2].title()), int(m[3]), int(m[1]), tzinfo=UTC)


def chart_runs(files):
    # First and last successful frame of each product catch most rolling-run changes.
    runs = []
    for prefix in ('tropical_pcpn_', 'tropical_uv850_', 'tropical_z500a_'):
        group = [p for p in files if Path(p).name.startswith(prefix)]
        for p in dict.fromkeys(group[:1] + group[-1:]):
            try:
                run = image_run(p)
                if run: runs.append(run)
            except Exception as exc:
                print('Map header:', type(exc).__name__)
    return runs


def field_sample(session, run, hour):
    params = dict(dir=f'/gfs.{run:%Y%m%d}/{run:%H}/atmos', file=f'gfs.t{run:%H}z.pgrb2.0p25.f{hour:03}',
                  subregion='', leftlon=47, rightlon=54, bottomlat=31, toplat=38)
    params.update({'var_'+v:'on' for v in 'PRMSL PRES TMP RH UGRD VGRD HGT CAPE VVEL'.split()})
    params.update({'lev_'+v:'on' for v in ('surface','mean_sea_level','2_m_above_ground','10_m_above_ground','850_mb','700_mb','500_mb')})
    r = session.get(URL, params=params, timeout=(8, 24)); r.raise_for_status()
    if not r.content.startswith(b'GRIB'): raise ValueError('GRIB unavailable')
    valid = run + timedelta(hours=hour)
    with MemoryFile(r.content) as mem, mem.open() as ds:
        a = {}
        for i in ds.indexes:
            t = ds.tags(i)
            if int(t['GRIB_REF_TIME'].split()[0]) != int(run.timestamp()) or int(t['GRIB_VALID_TIME'].split()[0]) != int(valid.timestamp()):
                raise ValueError('wrong cycle or lead')
            v = ds.read(i, masked=True).astype(float).filled(np.nan)
            if t['GRIB_ELEMENT']=='TMP':
                if t['GRIB_UNIT']=='[K]': v -= 273.15
                elif t['GRIB_UNIT']!='[C]': raise ValueError('temperature units')
            a[t['GRIB_ELEMENT'],t['GRIB_SHORT_NAME']] = v
        shape = (ds.height, ds.width)
        mask = geometry_mask([json.loads(GEO.read_text())['geometry']], shape, ds.transform, invert=True)
        y,x = np.indices(shape); lon,lat = ds.transform * (x+.5,y+.5)
    if mask.sum()<5: raise ValueError('province outside grid')
    # Compare to a regional belt, not to arbitrary absolute thresholds like 1013 hPa.
    radius = np.hypot((lon-lon[mask].mean())*91, (lat-lat[mask].mean())*111)
    belt = (radius>=130)&(radius<=245)
    ps = a['PRES','0-SFC']/100
    def level(k,p): return np.where(ps>p, a[k,f'{p*100}-ISBL'], np.nan)
    def avg(v, region=mask):
        vals = v[region]; good = np.isfinite(vals)
        if good.sum() < max(2, .25*len(vals)): raise ValueError('insufficient valid grid cells')
        return np.average(vals[good], weights=np.cos(np.radians(lat[region][good])))
    def contrast(v): return avg(v)-avg(v,belt)
    p = a['PRMSL','0-MSL']/100; z=level('HGT',500); t=level('TMP',850)
    u=level('UGRD',850); v=level('VGRD',850)
    # ~50 km smoothing; do not use below-ground 850 values in derivatives.
    w=gaussian_filter(np.isfinite(t).astype(float),1.5); sm=gaussian_filter(np.nan_to_num(t),1.5)/np.maximum(w,.001)
    gy,gx=np.gradient(sm,-27.8,22.9); grad=np.where((w>.55)&np.isfinite(t),np.hypot(gx,gy)*100,np.nan)
    adv=avg(np.where(np.isfinite(grad),-(u*gx+v*gy)*3.6*6,np.nan)) # K per 6h
    # Zonal trough signature vs flanks, reducing broad meridional height gradient.
    curve=avg(z-(np.roll(z,6,axis=1)+np.roll(z,-6,axis=1))/2)
    def uv(u,v): return (avg(u),avg(v))
    return dict(valid=valid,p=avg(p),pa=contrast(p),z=avg(z),curve=curve,t=avg(t),ta=contrast(t),
                t2=avg(a['TMP','2-HTGL']),rh=[avg(level('RH',h)) for h in (850,700,500)],
                wind=[uv(a['UGRD','10-HTGL'],a['VGRD','10-HTGL']),uv(u,v),uv(level('UGRD',500),level('VGRD',500))],
                shear=avg(np.hypot(level('UGRD',500)-u,level('VGRD',500)-v)),grad=avg(grad),adv=adv,
                omega=avg(level('VVEL',700)),cape=avg(a['CAPE','0-SFC']))


def wind(vector):
    u,v=vector; speed=np.hypot(u,v)
    if speed<1: return 'ضعیف'
    dirs=('شمالی','شمال‌شرقی','شرقی','جنوب‌شرقی','جنوبی','جنوب‌غربی','غربی','شمال‌غربی')
    return f'{dirs[round(math.degrees(math.atan2(-u,-v))/45)%8]} {speed:.0f}'


def summarize(rows,run,source):
    start,end=[r['valid'].astimezone(LOCAL) for r in (rows[0],rows[-1])]
    lines=['🌐 تحلیل سینوپتیکی و دینامیکی استان قم | سه روز آینده',
           f'منبع: دادهٔ شبکه‌ای مدل GFS از مرکز NOAA، اجرای {run:%Y-%m-%d %HZ}؛ {source}. نمونه‌های معتبر: {start:%m/%d %H:%M} تا {end:%m/%d %H:%M} تهران.']
    for j in range(0,12,4):
        day=rows[j:j+4]; mean=lambda k: np.mean([r[k] for r in day],axis=0)
        p=mean('pa'); low=min(day,key=lambda r:r['pa']); sig=[r for r in day if r['pa']<=-1.5];
        pressure='فشار نزدیک به پیرامون' if abs(p)<1.5 else ('فشار کمتر از پیرامون' if p<0 else 'فشار بیشتر از پیرامون')
        if sig:
            dyn=low['curve']<-8 and low['omega']<-.08; thermal=low['ta']>1.5 and low['curve']>=-8 and low['omega']>=-.08
            pressure+='؛ در فاز افت نسبی، '+('شواهد حمایت دینامیکی' if dyn else 'نشانهٔ مؤلفهٔ حرارتی' if thermal else 'منشأ حرارتی/دینامیکی نامعین')
        trough=mean('curve'); upper='انحنای سازگار با ناوه' if trough<-8 else 'انحنای سازگار با پشته' if trough>8 else 'بدون محور ناوه یا پشتهٔ آشکار'
        temps=[r['t2'] for r in day]; change=mean('t2')-np.mean([r['t2'] for r in rows[j-4:j]]) if j else None
        trans='' if change is None else f'، {abs(change):.1f}° '+('گرم‌تر' if change>=0 else 'سردتر')+' از بازهٔ قبل'
        lines.append(f"روز {j//4+1} ({day[0]['valid'].astimezone(LOCAL):%m/%d %H:%M} به بعد): {pressure}؛ فشار تراز دریا {min(r['p'] for r in day):.0f}–{max(r['p'] for r in day):.0f} hPa. در ۵۰۰: {upper}، ارتفاع {mean('z'):.0f} متر. دمای سطحیِ میانگین استان در نمونه‌ها {min(temps):.0f} تا {max(temps):.0f}°{trans}.")
    active=max(rows,key=lambda r:r['grad']); stamp=active['valid'].astimezone(LOCAL)
    def span(k): return f"{min(r[k] for r in rows):.0f} تا {max(r[k] for r in rows):.0f}"
    rh=np.array([r['rh'] for r in rows]); moisture='، '.join(f'{h}: {rh[:,i].min():.0f}–{rh[:,i].max():.0f}٪' for i,h in enumerate(('۸۵۰','۷۰۰','۵۰۰')))
    lines.append(f"باد در بیشترین تضاد دمایی ({stamp:%m/%d %H:%M})، از سطح تا ۸۵۰ و ۵۰۰ به‌ترتیب: {'، '.join(map(wind,active['wind']))} متر‌برثانیه. دمای ۸۵۰ در دوره {span('t')}°؛ رطوبت نسبی در ترازهای {moisture}.")
    bar=active['grad']>=1.5 and active['shear']>=8
    regime='نشانهٔ باروکلینی' if bar else 'نزدیک به باروتروپیک در مقیاس بررسی' if active['grad']<.7 and max(r['shear'] for r in rows)<6 else 'شواهد ناکافی برای غلبهٔ باروکلینی یا باروتروپی'
    fronts=[]
    for prev,r in zip(rows,rows[1:]):
        du=np.subtract(r['wind'][1],prev['wind'][1]); dt=r['t']-prev['t']
        if max(r['grad'],prev['grad'])>=2 and np.linalg.norm(du)>=4 and abs(dt)>=2 and dt*r['adv']>0 and abs(r['adv'])>=1:
            label='سرد' if dt<0 else 'گرم'; fronts.append(f"{label} حوالی {r['valid'].astimezone(LOCAL):%m/%d %H:%M}")
    front='نشانهٔ گذار جبهه‌ای احتمالی: '+ '؛ '.join(dict.fromkeys(fronts)) if fronts else 'عبور جبههٔ سرد یا گرم سیگنال منسجمی ندارد'
    lines.append(f"ساختار: {regime}؛ بیشینهٔ گرادیان ۸۵۰ {active['grad']:.1f} درجه در ۱۰۰ کیلومتر، با برش هم‌زمان ۸۵۰–۵۰۰ برابر {active['shear']:.0f} متر‌برثانیه. {front}؛ اکلوزیون از این شاخص‌ها قابل تأیید نیست.")
    peak=max(rows,key=lambda r:r['cape']); stability='پتانسیل همرفت ضعیف' if peak['cape']<100 else ('پتانسیل ناپایداری همراه با صعود تراز میانی' if peak['omega']<-.05 else 'انرژی همرفتی موجود، بدون صعود میانگین قابل‌ملاحظه در همان زمان')
    lines.append(f"پایداری: {stability}؛ اوج CAPE میانگین استان {peak['cape']:.0f} ژول‌برکیلوگرم در {peak['valid'].astimezone(LOCAL):%m/%d %H:%M}. این تحلیلِ مدل است، نه هشدار رسمی.")
    return '\n'.join(lines)


def bulletin(files, now=None):
    now=now or datetime.now(UTC); runs=chart_runs(files); known=set(runs)
    latest=now.replace(hour=now.hour//6*6,minute=0,second=0,microsecond=0)
    candidates=list(dict.fromkeys(sorted(known,reverse=True)+[latest-timedelta(hours=h) for h in (0,6,12,18)]))
    with requests.Session() as session:
        for run in candidates:
            age=(now-run).total_seconds()/3600
            if not 0<=age<=24: continue
            first=6*(int(age//6)+1); rows=[]
            try:
                # Start at the far lead: incomplete model runs fail before 11 other downloads.
                for h in reversed(range(first,first+72,6)):
                    if rows: time.sleep(1.1)
                    rows.append(field_sample(session,run,h))
                source=('هم‌اجرا با قاب‌های خوانده‌شدهٔ Tropical Tidbits' if known=={run} else
                        'قاب‌ها از اجراهای متفاوت‌اند؛ تطابق کامل نیست' if run in known else
                        'هم‌مدل با Tropical Tidbits؛ تطابق اجرای نقشه‌ها تأیید نشد')
                return summarize(rows[::-1],run,source)
            except Exception as exc:
                print('Regional GFS',run,type(exc).__name__,str(exc)[:180]); time.sleep(1.1)
    raise RuntimeError('No complete fresh GFS cycle')
