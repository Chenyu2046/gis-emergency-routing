"""Create presentation-ready PRIVATE cartography from the authorized real dataset.
Never publish these geographic maps without appropriate map presentation review.
"""
from pathlib import Path
import argparse
import numpy as np
import geopandas as gpd
import rasterio
from matplotlib.colors import LightSource,LinearSegmentedColormap
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection
from matplotlib.lines import Line2D
from shapely.geometry import box

def render(root,out):
    plt.rcParams.update({'font.family':'DejaVu Sans','axes.unicode_minus':False,'figure.facecolor':'#f6f7f2','axes.facecolor':'#f6f7f2'})
    out.mkdir(parents=True,exist_ok=True)
    p=root/'data/processed/emergency_data.gpkg';aoi=gpd.read_file(p,layer='aoi');study=aoi[aoi.name=='analysis_bbox'];bounds=study.total_bounds
    edges=gpd.read_file(p,layer='edges',columns=['segment_id','road_class','risk_proxy_level']).drop_duplicates('segment_id')
    haz=gpd.read_file(p,layer='hazard_environment');water=haz[haz.category.str.startswith('water')]
    fac=gpd.read_file(p,layer='facilities');hosp=fac[fac.fac_type=='hospital'];cand=fac[fac.selection_eligible]
    pop=gpd.read_file(p,layer='demand_points',columns=['population','snap_status'])
    with rasterio.open(root/'data/raw/dem_30m_utm48n.tif') as ds:
        dem=ds.read(1,masked=True);x0,y0,x1,y1=ds.bounds;extent=(x0,x1,y0,y1)
    with rasterio.open(root/'data/raw/slope_deg_utm48n.tif') as ds: slope=ds.read(1,masked=True)
    l,b,r,t=bounds;pad=500
    def axis(fig,position):
        ax=fig.add_axes(position);ax.set_xlim(l-pad,r+pad);ax.set_ylim(b-pad,t+pad);ax.set_aspect('equal');ax.set_xticks([]);ax.set_yticks([])
        for s in ax.spines.values():s.set_color('#c8d6d1');s.set_linewidth(.6)
        return ax
    def context(ax,bright=False):
        color='#ffffff' if bright else '#516761'
        study.boundary.plot(ax=ax,color=color,linewidth=1.2,linestyle='--',zorder=5)
        ax.annotate('N',xy=(r+pad-350,t+pad-270),xytext=(r+pad-350,t+pad-1030),ha='center',va='bottom',color=color,fontsize=10,fontweight='bold',arrowprops=dict(arrowstyle='-|>',color=color,lw=1.4),zorder=20)
        ax.plot([l-pad+350,l-pad+2350],[b-pad+430]*2,color=color,lw=3,zorder=20);ax.text(l-pad+1350,b-pad+560,'2 km',ha='center',color=color,fontsize=9,zorder=20)
    ramp=LinearSegmentedColormap.from_list('land',['#e8ead9','#b5c9af','#7e9f8a','#3b756c','#254d4a'])
    rgb=LightSource(azdeg=320,altdeg=40).shade(dem.filled(np.median(dem.compressed())),cmap=ramp,vert_exag=1,dx=30,dy=30,blend_mode='soft',vmin=float(dem.min()),vmax=float(np.percentile(dem.compressed(),99)))
    fig=plt.figure(figsize=(10,9),dpi=140);ax=axis(fig,[.015,.065,.97,.92]);ax.imshow(rgb,extent=extent,origin='upper');water.plot(ax=ax,color='#5caed4',linewidth=1.1,alpha=.8,zorder=4)
    major=edges[edges.road_class.isin(['motorway','trunk','primary','secondary','tertiary','motorway_link','trunk_link','primary_link','secondary_link'])]
    ax.add_collection(LineCollection([g.coords for g in major.geometry],colors='#f7fbf6',linewidths=.65,alpha=.85,zorder=4));context(ax,bright=True)
    fig.text(.03,.026,'Hillshade and arterial roads | Copernicus GLO-30 / OSM, 2026-12-01 | Teaching study',fontsize=9,color='#425e5a');fig.savefig(out/'terrain.png',dpi=140);plt.close(fig)
    fig=plt.figure(figsize=(10,9),dpi=140);ax=axis(fig,[.015,.070,.97,.91]);ax.imshow(slope,extent=extent,cmap=LinearSegmentedColormap.from_list('slope',['#e5eadd','#d8d6ac','#dcad60','#b85d35','#6c3a31']),vmin=0,vmax=35,origin='upper')
    riskcols={0:'#bec6c4',1:'#e09d44',2:'#ac3b35'}
    for j in (0,1,2):
        x=edges[edges.risk_proxy_level==j];ax.add_collection(LineCollection([g.coords for g in x.geometry],colors=riskcols[j],linewidths=.30 if j==0 else .75 if j==1 else 1.0,alpha=.65 if j==0 else .88,zorder=5+j))
    water.plot(ax=ax,color='#73b9d5',linewidth=.9,alpha=.8,zorder=4);context(ax)
    legend=[Line2D([0],[0],color=riskcols[i],lw=2,label=t) for i,t in [(0,'Low'),(1,'Reference medium'),(2,'Reference high')]]
    ax.legend(handles=legend,loc='upper left',frameon=True,facecolor='#f6f7f2',fontsize=9)
    fig.text(.03,.025,'Terrain/environment reference classes; not official hazard sites or probabilities. Copernicus / OSM.',fontsize=9,color='#425e5a');fig.savefig(out/'risk.png',dpi=140);plt.close(fig)
    fig=plt.figure(figsize=(10,9),dpi=140);ax=axis(fig,[.015,.070,.97,.91]);ax.set_facecolor('#edf0e8')
    ax.add_collection(LineCollection([g.coords for g in edges.geometry],colors='#bdc9c4',linewidths=.25,alpha=.55,zorder=1));water.plot(ax=ax,color='#9cc9d4',linewidth=.8,zorder=2)
    nonzero=pop[pop.population>0];sizes=np.clip(np.sqrt(nonzero.population)*1.2,1.0,16)
    ax.scatter(nonzero.geometry.x,nonzero.geometry.y,s=sizes,c=nonzero.population,cmap='viridis',vmin=0,vmax=float(nonzero.population.quantile(.98)),alpha=.6,linewidths=0,zorder=3)
    ax.scatter(cand.geometry.x,cand.geometry.y,s=35,c='#169981',marker='o',edgecolors='white',linewidths=.7,label='37 candidates',zorder=6)
    ax.scatter(hosp.geometry.x,hosp.geometry.y,s=60,c='#ad3a37',marker='+',linewidths=2.0,label='3 hospital POIs',zorder=7);context(ax);ax.legend(loc='upper left',fontsize=9,facecolor='#f6f7f2')
    fig.text(.03,.025,'WorldPop 2025 100 m estimates + OSM facilities; candidates are not officially verified shelters.',fontsize=9,color='#425e5a');fig.savefig(out/'population_facilities.png',dpi=140);plt.close(fig)

    # Private comparison map: measured model paths, actual OSM geometry, no external tiles.
    from backend.app.dataset import Dataset
    from backend.app.core.astar import astar
    from backend.app.core.graph import Scenario
    ds=Dataset(p);g=ds.graphs['drive'];d=ds.demo['drive'];u,v=d['source_node'],d['target_node'];sid=d['blocked_segment_id']
    base=astar(g,u,v);detour=astar(g,u,v,'time',Scenario(frozenset(g.segment_to_edges[sid])))
    assert base.reachable and detour.reachable and detour.cost>base.cost
    fig=plt.figure(figsize=(10,9),dpi=140);ax=axis(fig,[.015,.070,.97,.91]);ax.set_facecolor('#e9efe9')
    ax.imshow(rgb,extent=extent,origin='upper',alpha=.22,zorder=1);water.plot(ax=ax,color='#7cb9cb',linewidth=1.05,zorder=2)
    ax.add_collection(LineCollection([g.edges_by_id[es[0]].coords for es in g.segment_to_edges.values()],colors='#919f9c',linewidths=.42,alpha=.64,zorder=3))
    ax.plot(*zip(*base.coords),color='#fff',lw=4.2,zorder=5);ax.plot(*zip(*base.coords),color='#505e66',ls='--',lw=2.1,label='Baseline',zorder=6)
    ax.plot(*zip(*detour.coords),color='#fff',lw=4.2,zorder=7);ax.plot(*zip(*detour.coords),color='#127b97',lw=2.7,label='Simulated detour',zorder=8)
    closed=g.edges_by_id[g.segment_to_edges[sid][0]];ax.plot(*zip(*closed.coords),color='#c84744',lw=5.2,label='Simulated closure',zorder=10)
    for node,col,lab in [(u,'#137b67','Start'),(v,'#a73c36','End')]:
        x,y=g.nodes[node];ax.scatter(x,y,s=100,color=col,edgecolors='white',lw=1.5,zorder=12);ax.annotate(lab,(x,y),xytext=(9,8),textcoords='offset points',color=col,fontsize=11,fontweight='bold',zorder=13)
    context(ax);ax.legend(loc='upper left',fontsize=10,facecolor='#f6f7f2');fig.text(.03,.025,'OSM 2026-12-01 / model route; simulated closure, not an actual disaster. UTM 48N.',fontsize=9,color='#425e5a');fig.savefig(out/'route_comparison.png',dpi=140);plt.close(fig)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=Path('.'));p.add_argument('--out',type=Path,default=Path('docs/private/presentation/maps'));a=p.parse_args();render(a.root,a.out)
