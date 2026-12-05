from pathlib import Path
from datetime import datetime, timezone
import csv, html, json, math, shutil, sys
import requests
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.offsetbox import AnnotationBbox, OffsetImage
from matplotlib.backends.backend_pdf import PdfPages

ROOT = Path(__file__).resolve().parent
# API key, output stem, chart title, Persian title, unit
FIELDS = [
 ('temperature_2m','temperature','2 m temperature','دما','°C'),
 ('precipitation','precipitation','Hourly precipitation','بارش ساعتی','mm'),
 ('wind_speed_10m','wind','10 m wind speed','سرعت باد','m/s'),
 ('relative_humidity_2m','humidity','2 m relative humidity','رطوبت نسبی','%'),
 ('surface_pressure','pressure','Surface pressure','فشار سطح زمین','hPa'),
 ('boundary_layer_height','pbl','Planetary boundary layer height','ارتفاع لایه مرزی','m'),
 ('cape','cape','Convective available potential energy','انرژی پتانسیل همرفتی','J/kg'),
 ('lifted_index','li','Lifted index','شاخص صعود','K'),
 ('us_aqi','aqi','US Air Quality Index (CAMS)','شاخص کیفیت هوا','US AQI')]

def fetch(url, params):
    r=requests.get(url,params=params,timeout=(10,50)); r.raise_for_status(); return r.json()

def download(lat,lon):
    p=dict(latitude=lat,longitude=lon,timezone='auto',forecast_days=5)
    levels=(1000,975,950,925,900,850,800,700,600,500)
    profile_keys=[f'{k}_{l}hPa' for l in levels for k in ('wind_speed','wind_direction','geopotential_height')]
    w=fetch('https://api.open-meteo.com/v1/forecast',dict(p,models='gfs_seamless',hourly=','.join([f[0] for f in FIELDS[:-1]]+['wind_direction_10m']+profile_keys),daily='weather_code',wind_speed_unit='ms'))
    from datetime import timedelta
    local_today=(datetime.now(timezone.utc)+timedelta(seconds=w['utc_offset_seconds'])).date()
    if w['daily']['time'] != [(local_today+timedelta(days=i)).isoformat() for i in range(5)]:
        raise ValueError('API did not return the current local five-day window')
    h=w['hourly']; times=h['time']; days=w['daily']['time']; assert len(days)==5 and set(days)=={t[:10] for t in times}, 'Incomplete weather period'
    for key,*_ in FIELDS[:-1]:
        if len(h.get(key,[]))!=len(times): raise ValueError('Incomplete field: '+key)
    aq={}
    try:
        a=fetch('https://air-quality-api.open-meteo.com/v1/air-quality',dict(p,timezone=w['timezone'],hourly='us_aqi'))['hourly']; aq=dict(zip(a['time'],a['us_aqi']))
    except (requests.RequestException, KeyError, ValueError) as e: print('AQI unavailable:',e)
    h['us_aqi']=[aq.get(t) for t in times]; return w

def icon(c):
    if c is None:return 'unknown'
    if c>=95:return 'storm'
    if c in (71,73,75,77,85,86):return 'snow'
    if c>=51:return 'rain'
    return {0:'sun',1:'part',2:'part',3:'cloud',45:'fog',48:'fog'}.get(c,'unknown')

def num(x):return '—' if x is None else f'{x:g}'

def report(w,name,lat,lon,out):
    h=w['hourly']; times=h['time']; days=w['daily']['time']; codes=w['daily']['weather_code']; groups=[[i for i,t in enumerate(times) if t[:10]==d] for d in days]; esc=html.escape
    out.mkdir(parents=True); sections=[]; title=f'{name} | {lat:.5f}, {lon:.5f}'
    with PdfPages(out/'forecast_report.pdf') as pdf:
        for key,stem,en,fa,unit in FIELDS:
            y=h[key]; fig,ax=plt.subplots(figsize=(13,5)); fig.subplots_adjust(top=.76,bottom=.15,left=.09,right=.98); ax.plot([math.nan if v is None else v for v in y],color='#1676a6',lw=2); ax.set_xlim(-1,len(y)); ax.margins(y=.23);ax.grid(alpha=.2);ax.set_ylabel(unit);ax.set_xlabel(w['timezone']); ax.set_xticks([g[len(g)//2] for g in groups],days); fig.suptitle(f'{en} — {title}',fontweight='bold');
            for g,c in zip(groups,codes):
                mid=g[len(g)//2]; ax.add_artist(AnnotationBbox(OffsetImage(plt.imread(ROOT/'icons'/(icon(c)+'.png')),zoom=.44),(mid,1.09),xycoords=('data','axes fraction'),frameon=False,annotation_clip=False)); ax.axvline(g[0]-.5,color='grey',lw=.6,alpha=.5)
                good=[i for i in g if y[i] is not None and math.isfinite(y[i])];
                if not good: ax.text(mid,.5,'No data',ha='center',transform=ax.get_xaxis_transform(),color='gray');continue
                lo=min(good,key=y.__getitem__); hi=max(good,key=y.__getitem__)
                for i,label,dy in ([(lo,'min=max',8)] if y[lo]==y[hi] else [(lo,'min',-16),(hi,'max',8)]):
                    ax.scatter(i,y[i],s=14); ax.annotate(f'{label} {num(y[i])}',(i,y[i]),xytext=(0,dy),textcoords='offset points',ha='left' if i<5 else 'right' if i>len(y)-6 else 'center',fontsize=8)
            fig.savefig(out/(stem+'.png'),dpi=145);pdf.savefig(fig);plt.close(fig);sections.append(f'<section><h2>{fa} ({unit})</h2><img src="{stem}.png"></section>')
    from poster import poster
    from pbl_detail import render
    preferred=ROOT/'fonts'/'NotoNastaliqUrdu.ttf'
    poster(w,name,out/'forecast_poster.png',icon,nastaliq=preferred)
    if not render(w,w,out/'pbl_detail.png',name):
        raise ValueError('No usable boundary-layer wind profiles')
    sections[:0]=['<section><img src="forecast_poster.png" alt="پوستر پیش‌بینی پنج‌روزه"></section>', '<section><img src="pbl_detail.png" alt="لایه مرزی، باد انتقالی و نرخ تهویه"></section>']
    keys=[k for k,*_ in FIELDS]+['wind_direction_10m']; rows=[[t]+[h[k][i] for k in keys] for i,t in enumerate(times)]
    with (out/'gfs_point_forecast.csv').open('w',newline='',encoding='utf-8-sig') as f:
        writer=csv.writer(f); writer.writerow(['time_local']+keys);writer.writerows(rows)
    table=''.join('<tr><td>'+esc(r[0])+'</td>'+''.join('<td>'+num(v)+'</td>' for v in r[1:])+'</tr>' for r in rows); heads=['زمان محلی']+[f'{f[3]} ({f[4]})' for f in FIELDS]+['جهت باد (درجه)']; missing=[f[3] for f in FIELDS if any(v is None for v in h[f[0]])]; note='دادهٔ ناقص یا ناموجود: '+'، '.join(missing) if missing else ''
    (out/'forecast.html').write_text(f'<!doctype html><html lang="fa" dir="rtl"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>پیش‌بینی پنج‌روزه</title><style>body{{font:16px Tahoma;background:#eef2f6;color:#192d40;max-width:1300px;margin:auto;padding:1em}}section,header{{background:white;border-radius:16px;padding:1em;margin:1em 0;overflow:auto}}img{{width:100%}}td,th{{padding:.45em;text-align:center;border-bottom:1px solid #ddd}}</style><header><h1>پیش‌بینی پنج‌روزهٔ {esc(name)}</h1><p>عرض {lat:.6f}، طول {lon:.6f} | زمان محلی: {esc(w["timezone"])}</p>هواشناسی: GFS از Open-Meteo؛ کیفیت هوا: پیش‌بینی CAMS بر اساس مقیاس آمریکا، نه اندازه‌گیری ایستگاهی. خط تیره یعنی داده موجود نیست.<p>{note}</p></header>'+''.join(sections)+'<section><h2>جدول ساعتی</h2><table><tr>'+''.join('<th>'+v+'</th>' for v in heads)+'</tr>'+table+'</table></section></html>',encoding='utf-8'); (out/'run_info.json').write_text(json.dumps(dict(name=name,latitude=lat,longitude=lon,weather_grid=[w['latitude'],w['longitude']],timezone=w['timezone'],dates=days,retrieved_utc=datetime.now(timezone.utc).isoformat(),missing=missing),ensure_ascii=False,indent=2),encoding='utf-8')

def main():
    locs=json.loads((ROOT/'config.json').read_text(encoding='utf-8-sig'))['locations']; assert locs,'No locations'; stamp=datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S_%f'); failed=False
    for i,p in enumerate(locs,1):
        try:
            lat,lon=float(p['latitude']),float(p['longitude']); name=p['name'];
            if not (-90<=lat<=90 and -180<=lon<=180):raise ValueError('Coordinates outside allowed range')
            base=ROOT/'output' if i==1 else ROOT/'output'/f'point_{i}'; path=base/stamp; report(download(lat,lon),name,lat,lon,path); latest=base/'latest'; shutil.rmtree(latest,ignore_errors=True);shutil.copytree(path,latest);print(latest/'forecast.html')
        except Exception as e: print('Point',i,'failed:',repr(e),file=sys.stderr);failed=True
    return int(failed)

if __name__=='__main__':sys.exit(main())
