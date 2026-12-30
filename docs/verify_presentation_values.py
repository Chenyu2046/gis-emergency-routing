"""Validate native editable slide chart/table data against actual GIS experiment results.
Rendered visual review is an independent human/agent operation, indicated only when performed.
"""
import argparse,hashlib,json,math,zipfile,re
from pathlib import Path
from pptx import Presentation

def verify(file,kind,receipt,visual_reviewed):
    r=json.loads(receipt.read_text());sha=hashlib.sha256(file.read_bytes()).hexdigest()
    assert r['finalSha256']==sha and r['packageIntegrity']['finding_count']==r['presentationLayout']['finding_count']==0
    deck=Presentation(file);charts={};tables=[];assert len(deck.slides)==20
    for i,slide in enumerate(deck.slides,1):
        for s in slide.shapes:
            if s.has_chart:charts[i]=[[round(float(v),6) for v in g.values] for g in s.chart.series]
            if s.has_table:tables.append(i)
    assert tables==[5,8,18] and set(charts)=={12,16,18,19}
    sens=json.loads(Path('experiments/published/sensitivity.json').read_text())
    b=json.loads(Path('experiments/published/benchmark_summary.json').read_text());rows=[q for q in b if q['scenario']=='A_baseline']
    assert charts[12]==[[round(z['coverage_rate_pct'],2) for z in sens['coverage_grid'] if z['threshold_min']==10]]
    assert charts[16]==[[round(z['time_s'],2) for z in sens['damage_sweep']]]
    # JS Math.round on positive values rounds a half up, not Python bankers' rounding.
    assert charts[18]==[[math.floor(z['dijkstra_mean_expanded']+.5) for z in rows],[math.floor(z['astar_mean_expanded']+.5) for z in rows]]
    scenarios=json.loads(Path('experiments/published/scenario_results.json').read_text())
    assert charts[19]==[[round(r['fixed_coverage_pct'],4) for r in scenarios],[round(r['reselected_coverage_pct'],4) for r in scenarios]]
    with zipfile.ZipFile(file) as z:
        assert z.testzip() is None
        media=[n for n in z.namelist() if n.startswith('ppt/media/')]
        assert (len(media)==0 if kind=='public' else len(media)>=8)
        notes=[n for n in z.namelist() if re.fullmatch(r'ppt/notesSlides/notesSlide\d+\.xml',n)];assert len(notes)==20
    return {'kind':kind,'sha256':sha,'bytes':r['byteCount'],'slides':20,'native_charts':4,'native_tables':3,'media_parts':len(media),'package_findings':0,'layout_findings':0,'reimport_pass':True,'chart_validation_pass':True,'all_slides_rendered_and_visual_reviewed':visual_reviewed,'claim_boundary':'Structural validation and reviewed render, if marked; not Microsoft PowerPoint hardware execution.'}
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--kind',choices=('public','private'),required=True);p.add_argument('--pptx',type=Path,required=True);p.add_argument('--receipt',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--visual-reviewed',action='store_true');a=p.parse_args()
    r=verify(a.pptx,a.kind,a.receipt,a.visual_reviewed);a.out.write_text(json.dumps(r,indent=2)+'\n');print(r)
