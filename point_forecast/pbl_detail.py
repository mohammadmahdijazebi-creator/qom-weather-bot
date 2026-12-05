"""Plot local-hour PBL diagnostics; pressure heights in m MSL, speeds in m/s."""
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator,EngFormatter


def render(weather,profile,path,name='Qom'):
    w,p=weather['hourly'],profile['hourly']; assert w['time']==p['time'] and weather['timezone']==profile['timezone']; elev=profile['elevation']; levels=[int(k.split('_')[-1][:-3]) for k in p if k.startswith('geopotential_height_')]; height=np.asarray(w['boundary_layer_height'],float); winds=[]
    for i,top in enumerate(height):
        s=w['wind_speed_10m'][i]; angle=w['wind_direction_10m'][i]; col=[(0,s,angle),(10,s,angle)]
        for l in levels:
            h=p[f'geopotential_height_{l}hPa'][i]; sp=p[f'wind_speed_{l}hPa'][i]; dr=p[f'wind_direction_{l}hPa'][i];
            if None not in (h,sp,dr) and h-elev>10 and w['surface_pressure'][i] is not None and l<w['surface_pressure'][i]:col.append((h-elev,sp,dr))
        z,sp,dr=np.asarray(sorted(col),float).T
        if not np.isfinite(top) or top<=0 or top>z[-1]:winds.append(np.nan);continue
        knots=np.r_[z[z<top],top]; uv=[np.interp(knots,z,sp*f(np.deg2rad(dr))) for f in (np.cos,np.sin)]; winds.append(np.hypot(*[sum((v[:-1]+v[1:])*.5*np.diff(knots))/top for v in uv]))
    winds=np.asarray(winds); vr=winds*height; t=np.arange(len(height)); fig,ax=plt.subplots(figsize=(15.6,6.15)); fig.subplots_adjust(left=.07,right=.845,bottom=.21,top=.82); b=ax.twinx();c=ax.twinx();c.spines['right'].set_position(('outward',65)); red,green,blue='#994a40','#207540','#183b9a';ax.fill_between(t,0,height,color='#eadac1',alpha=.9);l1,=ax.plot(t,height,color=red,label='PBL height (m)');l2,=c.plot(t,winds,color=green,label='Transport wind (m/s)');l3,=b.plot(t,vr,color=blue,label='Ventilation rate (m²/s)');
    for a,color,lab in [(ax,red,'PBL height (m)'),(b,blue,'Ventilation rate (m²/s)'),(c,green,'Transport wind (m/s)')]:
        a.set_ylim(bottom=0);a.set_ylabel(lab,color=color);a.tick_params(axis='y',colors=color);a.spines['top'].set_visible(False);a.yaxis.set_major_locator(MaxNLocator(7))
    ax.set_xlim(0,len(t)-1);ax.grid(axis='y',alpha=.25);ax.set_axisbelow(True);ticks=t[::12];ax.set_xticks(ticks,[s[11:] for s in w['time'][::12]]);ax.tick_params(axis='x',labelsize=9)
    for j,day in enumerate(weather['daily']['time']):
        start=next(i for i,s in enumerate(w['time']) if s.startswith(day));ax.axvline(start,color='#adb8be',lw=.7);ax.text(start+11.5,1.025,day,transform=ax.get_xaxis_transform(),ha='center',size=10)
    # Fit color-coded extrema labels inside the axes, using a leader if displaced.
    fig.canvas.draw(); renderer=fig.canvas.get_renderer(); occupied=[]; bounds=ax.bbox
    for a,values,col,fmt in [(ax,height,red,'.0f'),(c,winds,green,'.1f'),(b,vr,blue,'.0f')]:
        for day in weather['daily']['time']:
            ix=[i for i,s in enumerate(w['time']) if s.startswith(day) and np.isfinite(values[i])];
            if not ix:continue
            low=min(ix,key=lambda i:values[i]); high=max(ix,key=lambda i:values[i]);
            for i,ismax in [(high,True)]+([] if low==high else [(low,False)]):
                text=('↕' if low==high else '▲' if ismax else '▼')+format(values[i],fmt); ann=a.annotate(text,(i,values[i]),xytext=(0,0),textcoords='offset points',ha='center',va='center',fontsize=7.7,color=col,zorder=10,bbox=dict(boxstyle='round,pad=.13',fc='white',ec='none',alpha=.86)); found=False
                for dy0 in (10,21,32,43,54):
                    for dy in ((dy0,-dy0) if ismax else (-dy0,dy0)):
                        for dx in (0,12,-12,24,-24,36,-36):
                            ann.set_position((dx,dy));r=ann.get_window_extent(renderer).expanded(1.12,1.22)
                            if bounds.contains(r.x0,r.y0) and bounds.contains(r.x1,r.y1) and not any(r.overlaps(q) for q in occupied):found=True;break
                        if found:break
                    if found:break
                occupied.append(r);a.plot(i,values[i],'.',color=col,ms=4);a.annotate('',(i,values[i]),xytext=(dx,dy),textcoords='offset points',arrowprops=dict(arrowstyle='-',lw=.55,color=col),zorder=6)
    fig.suptitle('Planetary Boundary Layer  —  '+name,size=20,weight='bold',y=.975);fig.legend(handles=[l1,l2,l3],loc='lower center',ncol=3,bbox_to_anchor=(.46,.067),frameon=False);fig.text(.07,.035,'GFS / Open-Meteo   |   '+weather['timezone']+'   |   ▲ daily max   ▼ daily min   •   Layer-mean transport wind   |   Ventilation rate = height × transport wind',size=9,color='#526674');ax.text(.51,.51,'Ali Jazebi',transform=ax.transAxes,ha='center',va='center',fontsize=40,color='#294856',alpha=.08,rotation=12);fig.savefig(path,dpi=165,facecolor='white');plt.close(fig);return np.isfinite(vr).sum()
