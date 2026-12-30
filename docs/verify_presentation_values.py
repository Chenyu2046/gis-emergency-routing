"""Validate native editable slide chart/table data against actual GIS experiment results.
Rendered visual review is an independent human/agent operation, indicated only when performed.
"""
import argparse,hashlib,json,math,zipfile,re
from xml.etree import ElementTree as ET
from pathlib import Path
from pptx import Presentation

def verify(file,kind,receipt,visual_reviewed):
    r=json.loads(receipt.read_text(encoding='utf-8'));sha=hashlib.sha256(file.read_bytes()).hexdigest()
    assert r['finalSha256']==sha and r['packageIntegrity']['finding_count']==r['presentationLayout']['finding_count']==0
    deck=Presentation(file);charts={};tables=[];assert len(deck.slides)==20
    for i,slide in enumerate(deck.slides,1):
        for s in slide.shapes:
            if s.has_chart:charts[i]=[[round(float(v),6) for v in g.values] for g in s.chart.series]
            if s.has_table:tables.append(i)
    assert tables==[5,8,18] and set(charts)=={12,16,18,19}
    sens=json.loads(Path('experiments/published/sensitivity.json').read_text(encoding='utf-8'))
    b=json.loads(Path('experiments/published/benchmark_summary.json').read_text(encoding='utf-8'));rows=[q for q in b if q['scenario']=='A_baseline']
    assert charts[12]==[[round(z['coverage_rate_pct'],2) for z in sens['coverage_grid'] if z['threshold_min']==10]]
    assert charts[16]==[[round(z['time_s'],2) for z in sens['damage_sweep']]]
    # JS Math.round on positive values rounds a half up, not Python bankers' rounding.
    assert charts[18]==[[math.floor(z['dijkstra_mean_expanded']+.5) for z in rows],[math.floor(z['astar_mean_expanded']+.5) for z in rows]]
    scenarios=json.loads(Path('experiments/published/scenario_results.json').read_text(encoding='utf-8'))
    assert charts[19]==[[round(r['fixed_coverage_pct'],4) for r in scenarios],[round(r['reselected_coverage_pct'],4) for r in scenarios]]
    with zipfile.ZipFile(file) as z:
        assert z.testzip() is None
        media=[n for n in z.namelist() if n.startswith('ppt/media/')]
        assert (len(media)==0 if kind=='public' else len(media)>=8)
        notes=[n for n in z.namelist() if re.fullmatch(r'ppt/notesSlides/notesSlide\d+\.xml',n)];assert len(notes)==20
        # Headline numbers and native table labels must also match experiment
        # sources; chart values alone are not enough to validate a whole deck.
        def slide_text(i):
            e=ET.fromstring(z.read(f'ppt/slides/slide{i}.xml'))
            return '\n'.join(x.text for x in e.iter() if x.tag.endswith('}t') and x.text)
        qa=json.loads(Path('experiments/published/course_topology_audit.json').read_text(encoding='utf-8'))['mode_topology']
        h=json.loads(Path('experiments/published/ground_failure_inventory_audit.json').read_text(encoding='utf-8'))['demo_drive_aggregate']
        c=json.loads(Path('experiments/published/candidate_site_review.json').read_text(encoding='utf-8'))['scenario_results'];base=next(x for x in c if x['k']==6 and x['threshold_s']==900 and x['scenario']=='baseline_all');strict=next(x for x in c if x['k']==6 and x['threshold_s']==900 and x['scenario'].endswith('80pct_sampled_slope_le10deg'))
        n=int(re.search(r'(\d+) passed',Path('experiments/published/final_pytest.txt').read_text(encoding='utf-8')).group(1))
        browsers=[json.loads(Path('experiments/published/'+p).read_text(encoding='utf-8')) for p in ('final_browser_checks.json','browser_state_regression_p16.json','browser_ground_failure_p16.json','browser_candidate_p16.json')]
        count=sum(len(b['checks']) for b in browsers)
        tokens={2:[f"{scenarios[1]['drive_network_time_s']-scenarios[0]['drive_network_time_s']:.2f} s",f"+{scenarios[2]['reselected_coverage_pct']-scenarios[2]['fixed_coverage_pct']:.2f} pp"],
                8:[f"{qa['drive']['directed_edges']:,}",f"{qa['walk']['directed_edges']:,}",f"{qa['drive']['undirected_physical_segments']:,}",f"{qa['walk']['undirected_physical_segments']:,}"],
                12:[f"{scenarios[0]['fixed_covered_population']:,.0f}",f"{scenarios[0]['fixed_coverage_pct']:.2f}%",f"{scenarios[0]['population_total']:,.2f}"],
                15:[f"{h['baseline_time_s']/60:.1f} min",f"{h['blocked_time_s']/60:.1f} min",f"{h['baseline_edge_count']} 条",f"{h['blocked_edge_count']} 条"],
                17:[f"{base['coverage_rate_pct']:.2f}%",f"{strict['coverage_rate_pct']:.2f}%",f"{base['covered_population']:,.0f}",f"{strict['covered_population']:,.0f}"],
                19:[f"{sum(x['combinations'] for x in sens['exhaustive_checks']):,}",f"{json.loads(Path('experiments/published/independent_coverage_oracle.json').read_text(encoding='utf-8'))['actual_boolean_decisions']:,}"],
                20:[f"{n} / {n}",str(count),'真实浏览器','Windows 实机']}
        for i,values in tokens.items():
            txt=slide_text(i)
            for value in values:assert value in txt,(i,value)
    return {'kind':kind,'sha256':sha,'bytes':r['byteCount'],'slides':20,'native_charts':4,'native_tables':3,'media_parts':len(media),'package_findings':0,'layout_findings':0,'reimport_pass':True,'chart_validation_pass':True,'headline_and_native_table_value_validation_pass':True,'all_slides_rendered_and_visual_reviewed':visual_reviewed,'claim_boundary':'Structural validation and reviewed render, if marked; not Microsoft PowerPoint hardware execution.'}
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--kind',choices=('public','private'),required=True);p.add_argument('--pptx',type=Path,required=True);p.add_argument('--receipt',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--visual-reviewed',action='store_true');a=p.parse_args()
    r=verify(a.pptx,a.kind,a.receipt,a.visual_reviewed);a.out.write_text(json.dumps(r,indent=2)+'\n', encoding='utf-8');print(r)
