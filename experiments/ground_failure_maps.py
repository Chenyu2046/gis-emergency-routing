"""Private maps of actual historic inventories and explicitly simulated F1 route."""
from pathlib import Path
import argparse,json
import geopandas as gpd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib import font_manager

def render(root,outdir):
    source=root/'data/private_input/ground_failure_inventory';gpk=source/'ground_failure_reference.gpkg';base=root/'data/processed/emergency_data.gpkg'
    roads=gpd.read_file(gpk,layer='road_historical_reference');xu=gpd.read_file(gpk,layer='xu2008_polygons');li=gpd.read_file(gpk,layer='li2008_polygons');gu=gpd.read_file(gpk,layer='gorum2008_points')
    aoi=gpd.read_file(base,layer='aoi');core=aoi[aoi.name=='analysis_bbox'];buffer=aoi[aoi.name!='analysis_bbox']
    hazards=gpd.read_file(base,layer='hazard_environment')
    water=hazards[(hazards.category=='waterbody_reference')|((hazards.category=='waterway_reference')&hazards.source_tag.isin(['waterway=river','waterway=canal','waterway=riverbank']))]
    scenario=json.loads((source/'scenario_segments.json').read_text(encoding='utf-8'));d=scenario['demo_drive'];closed=roads[roads.segment_id.isin(scenario['scenarios']['F1_xu_polygon_intersection'])]
    assert len(roads)==21423 and len(xu)==198 and len(li)==156 and len(gu)==76 and len(closed)==90 and all(x.crs.to_epsg()==32648 for x in (roads,xu,li,gu,core,buffer,water))
    for p in ['/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc','/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc']:
        if Path(p).is_file():font_manager.fontManager.addfont(p)
    ns={f.name for f in font_manager.fontManager.ttflist}
    family=next((n for n in ('Noto Sans CJK SC','Noto Sans CJK JP','Microsoft YaHei','SimHei') if n in ns),None)
    if family is None:raise RuntimeError('Chinese font needed')
    plt.rcParams.update({'font.family':family,'axes.unicode_minus':False,'figure.facecolor':'#f5f6f0','axes.facecolor':'#eff2ed'})
    l,b,r,t=buffer.total_bounds
    outdir.mkdir(parents=True,exist_ok=True)
    legend=[Patch(facecolor='#dc9658',edgecolor='#9c572f',label='Xu 滑坡面（198）'),Patch(facecolor='none',edgecolor='#4f67a4',linestyle='--',label='Li 滑坡面（156）'),Line2D([],[],marker='o',linestyle='',color='#6a387f',label='Gorum 滑坡点（76）'),Line2D([],[],color='#567079',lw=1.2,ls='--',label='教学研究范围')]
    def basefig(title,subtitle):
        fig=plt.figure(figsize=(10.7,9.1),dpi=160)
        fig.text(.035,.953,title,fontsize=19,fontweight='bold',color='#173741');fig.text(.036,.918,subtitle,fontsize=10.5,color='#526870')
        ax=fig.add_axes([.025,.105,.95,.80]);ax.set_xlim(l,r);ax.set_ylim(b,t);ax.set_aspect('equal');ax.set_xticks([]);ax.set_yticks([])
        for s in ax.spines.values():s.set_color('#b8c7c3');s.set_linewidth(.65)
        ax.add_collection(LineCollection([g.coords for g in roads.geometry],colors='#a9b9b7',linewidths=.25,alpha=.7,zorder=1))
        water.plot(ax=ax,color='#72a9b6',linewidth=.8,alpha=.78,zorder=2)
        xu.plot(ax=ax,color='#dc9658',edgecolor='#9c572f',linewidth=.45,alpha=.65,zorder=3)
        li.plot(ax=ax,color='none',edgecolor='#4f67a4',linewidth=.85,linestyle='--',zorder=4)
        gu.plot(ax=ax,color='#6a387f',markersize=5.8,alpha=.85,zorder=5)
        core.boundary.plot(ax=ax,color='#567079',linewidth=1.15,linestyle='--',zorder=6)
        ax.annotate('N',xy=(r-370,t-230),xytext=(r-370,t-1080),ha='center',va='bottom',color='#263c44',fontsize=11,fontweight='bold',arrowprops=dict(arrowstyle='-|>',color='#263c44',lw=1.5),zorder=10)
        ax.plot([l+430,l+2430],[b+380]*2,color='#263c44',lw=3,zorder=10);ax.text(l+1430,b+530,'2 km',ha='center',color='#263c44',fontsize=9,zorder=10)
        return fig,ax
    def footer(fig):
        fig.text(.035,.048,'Source: USGS GFDB / Xu et al. (2014), Li et al. (2014), Gorum et al. (2011)  •  © OpenStreetMap contributors',fontsize=8.3,color='#3b5b63')
        fig.text(.035,.022,'地表历史编目可能重叠，非现时危险度或实际封路；2026 OSM 静态路网，UTM 48N / EPSG:32648。',fontsize=9,color='#8b5b3d')
    fig,ax=basefig('2008 汶川地震历史滑坡编目与现状静态道路','同场地三套独立编目 · 不是相互独立的地震事件 · 不自动改变网络路权')
    ax.legend(handles=legend,loc='lower right',frameon=True,facecolor='#f5f6f0',edgecolor='#c3d0cb',fontsize=9,framealpha=.96)
    footer(fig);fig.savefig(outdir/'historical_inventory.png',dpi=160);plt.close(fig)
    fig,ax=basefig('历史滑坡面相交：F1 教学模拟绕行','当前 OSM 路段与 Xu 2008 滑坡面相交（90 条物理段）→ 显式模拟封闭')
    ax.add_collection(LineCollection([g.coords for g in closed.geometry],colors='#b43c36',linewidths=1.75,alpha=.95,zorder=7))
    for coords,color,ls,width,z in [(d['baseline_coords'],'#6a7078','--',2.25,8),(d['detour_coords'],'#0c8292','-',2.8,9)]:
        ax.plot([q[0] for q in coords],[q[1] for q in coords],color=color,linestyle=ls,lw=width,zorder=z)
    for coords,label,c,off in [(d['baseline_coords'][0],'起点','#127d6a',(4,-13)),(d['baseline_coords'][-1],'终点','#ac493a',(4,6))]:
        ax.scatter(*coords,s=55,facecolor=c,edgecolor='white',linewidth=1.4,zorder=11);ax.annotate(label,coords,xytext=off,textcoords='offset points',color=c,fontsize=9,zorder=12)
    key=[Line2D([],[],color='#6a7078',lw=2,ls='--',label='基线 22.8 min'),Line2D([],[],color='#0c8292',lw=3,label='模拟绕行 62.3 min'),Line2D([],[],color='#b43c36',lw=2,label='模拟封闭路段（90）')]+legend[:2]
    ax.legend(handles=key,loc='lower right',frameon=True,facecolor='#f5f6f0',edgecolor='#c3d0cb',fontsize=9,framealpha=.96)
    footer(fig);fig.savefig(outdir/'historical_route_scenario.png',dpi=160);plt.close(fig)
    print('PASS private real history maps: 198+156 actual clipped polygons, 76 historical points, 90 simulated closures, actual Dijkstra route coords')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=Path('.'));p.add_argument('--outdir',type=Path,default=Path('docs/private/presentation/maps'));a=p.parse_args();render(a.root,a.outdir)
