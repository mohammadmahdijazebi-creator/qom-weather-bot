from pathlib import Path
from datetime import date
from functools import lru_cache
import math
from PIL import Image, ImageDraw, ImageFont, ImageOps, features

import hashlib, re


def label_file(text, size):
    key=hashlib.sha256(f'{size}:{text}'.encode('utf-8')).hexdigest()[:24]
    return ROOT/'labels'/(key+'.png')


@lru_cache(128)
def persian_mask(text, size, nastaliq):
    # Approved static labels are already shaped, including ligatures and marks.
    path=label_file(text,size)
    if path.exists():
        with Image.open(path) as img: return img.convert('L')
    if RAQM:
        f=ImageFont.truetype(str(nastaliq),int(size*1.48)); kwargs={'direction':'rtl','language':'fa'}
    else:
        # DejaVu supports Arabic Presentation Forms; don't feed them to Nastaliq.
        f=font(size); text=shape(text); kwargs={}
    x0,y0,x1,y1=f.getbbox(text,**kwargs); mask=Image.new('L',(max(1,x1-x0),max(1,y1-y0)))
    ImageDraw.Draw(mask).text((-x0,-y0),text,font=f,fill=255,**kwargs)
    return mask

RAQM=features.check('raqm')
def shape(text):
    if RAQM: return text
    import arabic_reshaper
    from bidi.algorithm import get_display
    return get_display(arabic_reshaper.reshape(text))
from matplotlib import font_manager

ROOT=Path(__file__).resolve().parent
@lru_cache(None)
def font(size,bold=False):
    return ImageFont.truetype(font_manager.findfont(font_manager.FontProperties(family='DejaVu Sans',weight='bold' if bold else 'normal')),size)

def poster(w,name,out,icon,nastaliq=None):
    im=Image.new('RGB',(3000,1320),'#edf2f4'); d=ImageDraw.Draw(im); ink='#172e3c'; teal='#116e78'; subtle='#526b77'
    def txt(x,y,s,n=22,fill=ink,a='lm',b=False):
        s=str(s)
        if nastaliq and any('\u0600' <= c <= '\u06ff' for c in s):
            # Keep dates and Latin units in the original sans-serif face.
            parts=re.split(r'(\s*[A-Za-z0-9°%].*)',s,maxsplit=1); fa=parts[0].rstrip(); tail=''.join(parts[1:]).strip(); mask=persian_mask(fa,n,nastaliq); width=mask.width; tf=font(max(16,int(.83*n)),b); tw=d.textlength(tail,font=tf)+10 if tail else 0
            # Bound the ink, not the font's nominal size: Nastaliq has tall descenders.
            max_h=72 if n==52 else (29 if n==25 else 53)
            if mask.height>max_h:
                mask=mask.resize((max(1,round(width*max_h/mask.height)),max_h),Image.Resampling.LANCZOS); width=mask.width
            left=x-({'l':0,'m':.5,'r':1}[a[0]])*(width+tw)
            if tail:d.text((left,y),tail,font=tf,anchor='lm',fill=fill)
            im.paste(fill,(round(left+tw),round(y-mask.height/2),round(left+tw)+width,round(y-mask.height/2)+mask.height),mask)
        else:d.text((x,y),s,font=font(n,b),fill=fill,anchor=a)
    def card(x,y,width,height): d.rounded_rectangle((x,y,x+width,y+height),radius=16,fill='white')
    def symbol(x,y,c,n):
        with Image.open(ROOT/'icons'/(icon(c)+'.png')) as f:
            f=f.convert('RGBA').resize((n,n),Image.Resampling.LANCZOS); im.paste(f,(int(x-n/2),int(y-n/2)),f)
    h=w['hourly'];days=w['daily']['time'];codes=w['daily']['weather_code']; groups=[[i for i,t in enumerate(h['time']) if t[:10]==day] for day in days]; city='قم' if name.lower()=='qom' else name
    card(18,18,1472,812); top=18
    if name.lower()=='qom':
        im.paste(ImageOps.fit(Image.open(ROOT/'qom_banner.jpg'),(1440,133)),(34,34));top=165
    txt(44,top+52,name+'  /  Iran' if name.lower()=='qom' else name,42,b=True);txt(1460,top+52,'پیش‌بینی پنج‌روزهٔ '+city,52,a='rm',b=True)
    txt(46,top+103,'FIVE-DAY WEATHER FORECAST',25,teal,b=True);txt(1460,top+103,'زمان محلی  •  '+days[0]+'   —   '+days[-1],25,subtle,'rm');
    centers=[135,395,625,812,997,1194,1380];heads=['روز / تاریخ','وضعیت آسمان','کمینه °C','بیشینه °C','باد m/s','رطوبت %','بارش mm'];d.rounded_rectangle((34,314,1474,378),radius=10,fill='#e1edef');
    for x,s in zip(centers,heads):txt(x,346,s,24,teal,'mm',True)
    cond={'sun':'صاف','part':'کمی ابری','cloud':'ابری','rain':'بارانی','snow':'برفی','fog':'مه','storm':'توفانی','unknown':'نامشخص'}
    for j,(day,g,c) in enumerate(zip(days,groups,codes)):
        y=420+78*j
        if j%2:d.rectangle((34,y-37,1474,y+37),fill='#f2f7f8')
        txt(135,y-11,['دوشنبه','سه‌شنبه','چهارشنبه','پنجشنبه','جمعه','شنبه','یکشنبه'][date.fromisoformat(day).weekday()],25,a='mm',b=True);txt(135,y+17,day,19,subtle,'mm'); symbol(309,y,c,45);txt(430,y,'باران‌ریزه' if c in (51,53,55) else cond[icon(c)],24,a='mm')
        for x,k,fn in zip(centers[2:],['temperature_2m','temperature_2m','wind_speed_10m','relative_humidity_2m','precipitation'],[min,max,max,max,sum]):
            vs=[h[k][i] for i in g]; val='—' if None in vs else f'{fn(vs):.1f}'.removesuffix('.0');txt(x,y,val,27,a='mm',b=True)
    txt(1456,799,'باد و رطوبت: بیشینهٔ روز   •   بارش: مجموع روز',22,subtle,'rm');txt(50,799,'01   /   DAILY OUTLOOK',20,teal,b=True)
    charts=[('temperature_2m','دمای دو متری','°C'),('wind_speed_10m','سرعت باد ده متری','m/s'),('relative_humidity_2m','رطوبت نسبی','%'),('precipitation','بارش ساعتی','mm'),('surface_pressure','فشار سطح زمین','hPa'),('cape','انرژی پتانسیل همرفتی','J/kg'),('lifted_index','شاخص صعود','K'),('us_aqi','شاخص کیفیت هوا','US AQI')];pos=[(1505,18),(2250,18),(1505,430),(2250,430),(18,844),(761,844),(1505,844),(2250,844)]
    for j,((k,title,unit),(x,y)) in enumerate(zip(charts,pos)):
        card(x,y,730,400);txt(x+25,y+42,f'{j+2:02}   /   {unit}',23,teal,b=True);txt(x+705,y+42,title,30,ink,'rm',True)
        vals=h[k]; ok=[v for v in vals if v is not None];lo=min(ok,default=0);hi=max(ok,default=1);pad=max((hi-lo)*.16,.1);mn=lo-pad;mx=hi+pad
        if k not in ('temperature_2m','lifted_index'):mn=max(0,mn)
        left=x+76;right=x+703;bottom=y+333;top=y+116
        X=lambda i:left+i*(right-left)/(len(vals)-1); Y=lambda v:bottom-(v-mn)/(mx-mn)*(bottom-top)
        for t in range(4):
            v=mn+(mx-mn)*t/3;yy=Y(v);d.line((left,yy,right,yy),fill='#dee8e9',width=2);txt(left-8,yy,f'{v:.1f}'.removesuffix('.0'),17,subtle,'rm')
        for day,g,c in zip(days,groups,codes):
            xx=X(sum(g)/len(g));symbol(xx,y+85,c,38);txt(xx,bottom+32,day[5:].replace('-','/'),21,subtle,'mm');d.line((X(g[0]),top,X(g[0]),bottom),fill='#e6edef')
        prev=None
        for i,v in enumerate(vals):
            if v is None:prev=None;continue
            pt=(X(i),Y(v));
            if k=='precipitation' and v>0:d.line((pt[0],bottom,*pt),fill=teal,width=5)
            elif prev:d.line((*prev,*pt),fill=teal,width=4)
            prev=pt
        if not ok:txt((left+right)/2,(top+bottom)/2,'داده موجود نیست',23,subtle,'mm')
        elif hi!=lo:
            for v,dy in [(hi,-12),(lo,14)]:
                i=vals.index(v);xx=X(i);yy=Y(v);d.ellipse((xx-4,yy-4,xx+4,yy+4),fill=teal);txt(min(right-22,max(left+22,xx)),yy+dy,f'{v:g}',17,teal,'mm',True)
    txt(37,1281,'GFS  /  Open-Meteo     •     Air quality: CAMS     |     '+w['timezone'],23,subtle);txt(2947,1281,'Ali Jazebi',36,'#a1b3ba','rm',True)
    wm=Image.new('RGBA',(650,120));ImageDraw.Draw(wm).text((325,60),'Ali Jazebi',font=font(76,True),fill=(31,62,73,23),anchor='mm');wm=wm.rotate(13,expand=True,resample=Image.Resampling.BICUBIC);im.paste(wm,(390,429),wm);im.save(out,optimize=True)
