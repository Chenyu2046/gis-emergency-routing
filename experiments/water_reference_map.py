"""Render private actual historical surface-water evidence, not a hazard map."""
from pathlib import Path
import argparse,json
import numpy as np
import geopandas as gpd
import rasterio
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from pipeline.collect_water_reference import COLORS,SOURCE_ATTR

def render(root,out):
    base=root/'data/processed/emergency_data.gpkg';src=root/'data/private_input/water_reference'
    roads=gpd.read_file(src/'road_water_reference.gpkg',layer='road_water_reference')
    aoi=gpd.read_file(base,layer='aoi');study=aoi[aoi.name=='analysis_bbox'];buf=aoi[aoi.name!='analysis_bbox'];assert not study.empty and not buf.empty
    hazards=gpd.read_file(base,layer='hazard_environment');water=hazards[(hazards.category=='waterbody_reference')|((hazards.category=='waterway_reference')&hazards.source_tag.isin(['waterway=river','waterway=canal','waterway=riverbank']))]
    compare=roads[(roads.distance_jrc_positive_m<=120)&(roads.distance_osm_water_m>120)]
    audit=json.loads((root/'experiments/published/water_reference_audit.json').read_text(encoding='utf-8'));assert len(compare)==audit['threshold_cross_comparison']['120m']['jrc_only']
    with rasterio.open(src/'occurrence_30m_utm48n.tif') as ds:
        z=ds.read(1);l,b,r,t=ds.bounds;ext=(l,r,b,t)
    rgba=np.zeros((*z.shape,4),dtype=np.uint8)
    for mask,c in zip(((z>=1)&(z<=9),(z>=10)&(z<=49),(z>=50)&(z<=100)),COLORS):rgba[mask]=c
    from matplotlib import font_manager
    # Matplotlib may ignore TTC family aliases even though fontconfig knows
    # them. Register the available actual font files and use the family name
    # exposed by Matplotlib. Windows users may use Microsoft YaHei instead.
    fonts=['/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc','/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc']
    for font in fonts:
        if Path(font).is_file():font_manager.fontManager.addfont(font)
    names={f.name for f in font_manager.fontManager.ttflist}
    family=next((n for n in ('Noto Sans CJK SC','Noto Sans CJK JP','Microsoft YaHei','SimHei') if n in names),None)
    if family is None:raise RuntimeError('A Chinese-capable local font is required for this private map render.')
    plt.rcParams.update({'font.family':family,'axes.unicode_minus':False,'figure.facecolor':'#f5f6f0','axes.facecolor':'#eff2ed'})
    fig=plt.figure(figsize=(10.7,9.1),dpi=160)
    fig.text(.035,.955,'历史水体出现频率与道路邻水环境',fontsize=18,fontweight='bold',color='#173741')
    fig.text(.036,.922,'1984–2024 遥感观测 · 辅助参照 · 不参与路权或封闭模型',fontsize=10.5,color='#526870')
    ax=fig.add_axes([.025,.105,.95,.80]);ax.set_xlim(l,r);ax.set_ylim(b,t);ax.set_aspect('equal');ax.set_xticks([]);ax.set_yticks([])
    for s in ax.spines.values():s.set_color('#b8c7c3');s.set_linewidth(.7)
    ax.add_collection(LineCollection([g.coords for g in roads.geometry],colors='#a5b6b5',linewidths=.25,alpha=.7,zorder=1))
    ax.imshow(rgba,extent=ext,origin='upper',interpolation='nearest',zorder=2)
    water.plot(ax=ax,color='#5b9dab',linewidth=.7,alpha=.85,zorder=3)
    ax.add_collection(LineCollection([g.coords for g in compare.geometry],colors='#db905a',linewidths=.95,alpha=.95,zorder=4))
    study.boundary.plot(ax=ax,color='#567079',linewidth=1.2,linestyle='--',zorder=5)
    # Actual UTM coordinates; scale and orientation remain explicit.
    ax.annotate('N',xy=(r-370,t-230),xytext=(r-370,t-1080),ha='center',va='bottom',color='#263c44',fontsize=11,fontweight='bold',arrowprops=dict(arrowstyle='-|>',color='#263c44',lw=1.5),zorder=10)
    ax.plot([l+430,l+2430],[b+380]*2,color='#263c44',lw=3,zorder=10);ax.text(l+1430,b+530,'2 km',ha='center',color='#263c44',fontsize=9,zorder=10)
    legend=[Patch(facecolor=np.array(c)/255,label=lab) for c,lab in zip(COLORS,['1–9% 历史水体','10–49% 历史水体','≥50% 历史水体'])]
    legend += [Line2D([0],[0],color='#5b9dab',lw=2,label='OSM 主要水系'),Line2D([0],[0],color='#db905a',lw=2,label='JRC 120m 内但 OSM >120m（803 段，供复核）'),Line2D([0],[0],color='#567079',lw=1.2,ls='--',label='教学分析范围')]
    ax.legend(handles=legend,loc='upper left',frameon=True,facecolor='#f5f6f0',edgecolor='#c3d0cb',fontsize=9,framealpha=.96)
    fig.text(.035,.046,'Source: EC JRC/Google (v1.5 2024)  •  © OpenStreetMap contributors  •  UTM 48N, EPSG:32648',fontsize=8.5,color='#3b5b63')
    fig.text(.035,.021,'历史检测水面及几何邻近不等于洪水概率、道路淹没或实际灾情。水体可能为正常河道、水库，跨水道路可能是桥梁。',fontsize=9,color='#8b5b3d')
    out.parent.mkdir(parents=True,exist_ok=True);fig.savefig(out,dpi=160);plt.close(fig)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=Path('.'));p.add_argument('--out',type=Path,default=Path('docs/private/presentation/maps/water_occurrence.png'));a=p.parse_args();render(a.root,a.out)
