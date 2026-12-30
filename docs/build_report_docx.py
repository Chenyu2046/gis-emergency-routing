"""Render the private course report as an editable Word document from the corrected Markdown and actual images.
No team/teacher information is invented. Run from project root only with private data permission.
"""
from pathlib import Path
import argparse,json,re
from docx import Document
from docx.shared import Cm,Pt,RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.enum.table import WD_TABLE_ALIGNMENT,WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.section import WD_SECTION

CJK='Noto Serif CJK SC';LATIN='Times New Roman';INK='1C383B';TEAL='174F54';GRAY='5E6565'

def set_font(obj,size=None,bold=None,color=None,face=CJK):
    obj.font.name=LATIN
    if size:obj.font.size=Pt(size)
    if bold is not None:obj.font.bold=bold
    if color:obj.font.color.rgb=RGBColor.from_string(color)
    elm=obj.element if hasattr(obj,'element') else obj._element
    prop=elm.get_or_add_rPr();fonts=prop.rFonts
    if fonts is None:fonts=OxmlElement('w:rFonts');prop.insert(0,fonts)
    fonts.set(qn('w:eastAsia'),face);fonts.set(qn('w:ascii'),LATIN);fonts.set(qn('w:hAnsi'),LATIN)
    for k in ['asciiTheme','hAnsiTheme','eastAsiaTheme','cstheme']:fonts.attrib.pop(qn('w:'+k),None)

def setup(d):
    sec=d.sections[0];sec.page_width=Cm(21);sec.page_height=Cm(29.7);sec.top_margin=Cm(2.2);sec.bottom_margin=Cm(2.0);sec.left_margin=Cm(2.3);sec.right_margin=Cm(2.3);sec.header_distance=Cm(.9);sec.footer_distance=Cm(.8);sec.different_first_page_header_footer=True
    for name,size,bold,color in [('Normal',11.5,False,'202020'),('Title',24,True,INK),('Heading 1',16,True,INK),('Heading 2',13,True,INK),('Heading 3',12,True,INK),('Caption',10,False,GRAY),('List Bullet',11.5,False,'202020'),('List Number',11.5,False,'202020')]:
        style=d.styles[name];set_font(style,size,bold,color)
        p=style.paragraph_format;p.space_after=Pt(5);p.line_spacing=1.25
        if name.startswith('Heading'):p.keep_with_next=True;p.space_before=Pt(13);p.space_after=Pt(6)
        if name=='Title':p.keep_with_next=True
    for border in d.styles['Title'].element.xpath('./w:pPr/w:pBdr/w:bottom'):border.set(qn('w:val'),'nil')
    d.styles['Normal'].paragraph_format.first_line_indent=Cm(.65)
    # Repeated headers & native page field (cover remains unnumbered visually).
    h=sec.header.paragraphs[0];h.alignment=WD_ALIGN_PARAGRAPH.RIGHT;set_font(h.add_run('空间信息感知综合实训报告　方案五'),9,False,GRAY)
    f=sec.footer.paragraphs[0];f.alignment=WD_ALIGN_PARAGRAPH.CENTER;set_font(f.add_run('第 '),9,False,GRAY)
    fld=OxmlElement('w:fldSimple');fld.set(qn('w:instr'),'PAGE');f._p.append(fld);set_font(f.add_run(' 页'),9,False,GRAY)
    update=OxmlElement('w:updateFields');update.set(qn('w:val'),'true');d.settings.element.append(update)
    props=d.core_properties;props.title='基于 GIS 网络分析的灾害应急疏散与救援路径优化系统开发';props.subject='综合实训方案五 私有报告';props.author='课程项目组（真实信息待填）';props.keywords='GIS; Dijkstra; A*; MCLP; WebGIS'

def inline(p,text,size=None):
    # Preserve emphasis and code labels; no raw Markdown tokens.
    for k,piece in enumerate(re.split(r'(\*\*.+?\*\*|`[^`]+`)',text)):
        if not piece:continue
        bold=piece.startswith('**') and piece.endswith('**');code=piece.startswith('`') and piece.endswith('`')
        r=p.add_run(piece[2:-2] if bold else piece[1:-1] if code else piece)
        set_font(r,size,bold or None)
    return p

def paragraph(d,text,style=None,no_indent=False):
    p=d.add_paragraph(style=style);inline(p,text)
    if no_indent:p.paragraph_format.first_line_indent=Cm(0)
    return p

def add_table(d,rows,compact=False,widths=None):
    count=len(rows[0]);t=d.add_table(rows=len(rows),cols=count);t.autofit=False;t.alignment=WD_TABLE_ALIGNMENT.CENTER;t.style='Table Grid'
    # Widths match content type, avoid splitting dense text cells.
    if widths:w=widths
    elif count==4:w=[3.05,4.05,3.7,5.6]
    elif count==5:w=[3.0,2.8,4.0,3.9,2.7]
    elif count==7:w=[2.75]+[2.27]*6
    elif count==3:w=[7.1,4.65,4.65]
    else:w=[16.4/count]*count
    scale=16.4/sum(w);w=[v*scale for v in w]
    for k,a in enumerate(w):t.columns[k].width=Cm(a)
    for i,row in enumerate(rows):
        trpr=t.rows[i]._tr.get_or_add_trPr();cant=OxmlElement('w:cantSplit');trpr.append(cant)
        if i==0:
            hdr=OxmlElement('w:tblHeader');trpr.append(hdr)
        for j,txt in enumerate(row):
            cell=t.cell(i,j);cell.width=Cm(w[j]);cell.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
            cell.text='';p=cell.paragraphs[0];p.paragraph_format.first_line_indent=Cm(0);p.paragraph_format.space_before=Pt(0.5 if compact else 2);p.paragraph_format.space_after=Pt(1 if compact else 3);p.paragraph_format.line_spacing=1.0 if compact else 1.12
            p.alignment=WD_ALIGN_PARAGRAPH.LEFT if j==0 or (count==4 and j>=1) else WD_ALIGN_PARAGRAPH.CENTER
            run=p.add_run(txt);set_font(run,9.3,i==0,'FFFFFF' if i==0 else '202020')
            tcPr=cell._tc.get_or_add_tcPr();shade=OxmlElement('w:shd');shade.set(qn('w:fill'),'214D53' if i==0 else ('F2F6F2' if i%2==0 else 'FFFFFF'));tcPr.append(shade)
            if i==0 or ((compact or (len(rows)<=5 and sum(len(x) for row in rows for x in row)<360)) and i<len(rows)-1):p.paragraph_format.keep_with_next=True
    d.add_paragraph().paragraph_format.space_after=Pt(0)

def figure(d,path,caption,width=15):
    if not path.is_file():raise FileNotFoundError(path)
    p=d.add_paragraph();p.alignment=WD_ALIGN_PARAGRAPH.CENTER;p.paragraph_format.first_line_indent=Cm(0);p.paragraph_format.keep_with_next=True;p.paragraph_format.space_after=Pt(3)
    p.add_run().add_picture(str(path),width=Cm(width));c=d.add_paragraph(style='Caption');c.alignment=WD_ALIGN_PARAGRAPH.CENTER;c.paragraph_format.first_line_indent=Cm(0);c.paragraph_format.space_after=Pt(8);inline(c,caption,10)

def cover(d):
    p=d.add_paragraph();p.alignment=WD_ALIGN_PARAGRAPH.CENTER;p.paragraph_format.space_before=Pt(60);p.paragraph_format.first_line_indent=Cm(0);set_font(p.add_run('成都理工大学'),20,True,INK)
    p=d.add_paragraph();p.alignment=WD_ALIGN_PARAGRAPH.CENTER;p.paragraph_format.first_line_indent=Cm(0);p.paragraph_format.space_before=Pt(28);set_font(p.add_run('空间信息感知综合实训报告'),20,True,INK)
    p=d.add_paragraph();p.alignment=WD_ALIGN_PARAGRAPH.CENTER;p.paragraph_format.first_line_indent=Cm(0);set_font(p.add_run('方案五'),13,False,TEAL)
    p=d.add_paragraph();p.alignment=WD_ALIGN_PARAGRAPH.CENTER;p.paragraph_format.first_line_indent=Cm(0);p.paragraph_format.space_before=Pt(30);set_font(p.add_run('基于 GIS 网络分析的灾害应急疏散\n与救援路径优化系统开发'),23,True,INK)
    for a in ['研究区：四川省都江堰市城区及龙门山前缘','小组编号：________________________','小组成员及学号：__________________','指导教师：________________________','研究区/数据源教师审核：待确认','提交日期：________________________']:
        p=d.add_paragraph();p.alignment=WD_ALIGN_PARAGRAPH.CENTER;p.paragraph_format.first_line_indent=Cm(0);p.paragraph_format.space_before=Pt(10 if '研究区：' in a else 2);set_font(p.add_run(a),12)
    p=d.add_paragraph();p.alignment=WD_ALIGN_PARAGRAPH.CENTER;p.paragraph_format.first_line_indent=Cm(0);p.paragraph_format.space_before=Pt(18);set_font(p.add_run('2026 年 12 月　教学研究与模拟，非实际灾害指挥'),10,False,GRAY)
    d.add_page_break()

def entries(lines):
    result=[]
    for line in lines:
        text=line.strip()
        if text.startswith('## '):result.append((1,text[3:]))
        elif text.startswith('### '):result.append((2,text[4:]))
    result.extend([(1,'附录 A　交付材料与验收索引'),(1,'附录 B　小组真实分工及指导审核（待组员填写）')])
    return result

def bookmark(p,number):
    start=OxmlElement('w:bookmarkStart');start.set(qn('w:id'),str(number));start.set(qn('w:name'),f'GIS_SEC_{number}')
    end=OxmlElement('w:bookmarkEnd');end.set(qn('w:id'),str(number))
    p._p.insert(1 if p._p.pPr is not None else 0,start);p._p.append(end)

def contents(d,items,page_map):
    # Native editable paragraphs with right-tab dot leaders and hyperlink
    # PAGEREF fields. Cached page numbers match paired final PDF rendering.
    p=d.add_paragraph();p.alignment=WD_ALIGN_PARAGRAPH.CENTER;p.paragraph_format.first_line_indent=Cm(0);p.paragraph_format.space_after=Pt(10);set_font(p.add_run('目　录'),19,True,INK)
    for number,(level,title) in enumerate(items,1):
        p=d.add_paragraph();fmt=p.paragraph_format
        fmt.left_indent=Cm(.40 if level==2 else 0);fmt.first_line_indent=Cm(0);fmt.space_after=Pt(0.3);fmt.space_before=Pt(0);fmt.line_spacing=Pt(14.5)
        fmt.tab_stops.add_tab_stop(Cm(16.0 if level==1 else 15.6),WD_TAB_ALIGNMENT.RIGHT,WD_TAB_LEADER.DOTS)
        # Keep the clickable label in the same text style as the body.
        hyperlink=OxmlElement('w:hyperlink');hyperlink.set(qn('w:anchor'),f'GIS_SEC_{number}')
        run=p.add_run(title);set_font(run,10.5,level==1,INK if level==1 else '303030');p._p.remove(run._r);hyperlink.append(run._r);p._p.append(hyperlink)
        p.add_run('\t')
        field=OxmlElement('w:fldSimple');field.set(qn('w:instr'),f'PAGEREF GIS_SEC_{number} \\h')
        run=p.add_run(str(page_map.get(title,'—')));set_font(run,10.5,level==1,GRAY);p._p.remove(run._r);field.append(run._r);p._p.append(field)
    p=d.add_paragraph();p.paragraph_format.first_line_indent=Cm(0);p.paragraph_format.space_before=Pt(8);set_font(p.add_run('页码按配套 PDF；Word 内容修改后，可更新域重新生成页码。'),9,False,GRAY)

def main(root,out,page_map=None):
    src=root/'docs/private/实训总报告.md';text=src.read_text(encoding='utf-8');text=text.split('## 最终课程专项复验补充')[0];lines=text.splitlines();start=lines.index('## 摘要');lines=lines[start:]
    d=Document();setup(d);cover(d)
    items=entries(lines);bookmarks={title:i for i,(_,title) in enumerate(items,1)};contents(d,items,page_map or {})
    maps=root/'docs/private/presentation/maps';shots=root/'experiments/outputs/e2e-p16-final';exper=root/'experiments/outputs';figures={
      '## 3 网络构建与空间数据库':[(maps/'terrain.png','图 1　研究区地形、骨干道路与水系（Copernicus GLO-30、OSM 真实来源；研究区非行政边界）',10.4),(maps/'population_facilities.png','图 2　人口格网和医院/候选设施（WorldPop 2025 模型、OSM；非官方避难场所）',10.4)],
      '### 4.2 Dijkstra 与 A*':[(maps/'risk.png','图 3　坡度与危险环境参考分级（教学代理，非灾害概率或官方隐患图）',9.5)],
      '### 4.3 方向敏感服务区':[(maps/'hand_calculation.png','图 4　独立合成7节点、10有向边手算图（L为米，t为秒；非真实研究区空间数据）',15.4)],
      '## 6 测试、PStack 阶段迭代与实验':[(shots/'01_route.png','图 5　真实生产构建 WebGIS 路径分析界面（本地 Chromium 实际截图）',13.5),(shots/'11_historical_reference.png','图 6　可选历史报告定位误差圈；粗精度报告不显示，历史数据不影响权重',13.5)],
      '### 6.3 灾损情景比较（均为模拟）':[(exper/'efficiency.png','图 7　真实同输入基线组平均扩展节点（包含不可达样本）',14.9)],
      '### 6.4 最大覆盖曲线':[(maps/'route_comparison.png','图 8　同一真实道路 OD 的模型基线与模拟闭路绕行（非真实事故）',13.5)],
      '### 6.5 深度迭代：敏感性与独立精确校验':[(shots/'07_isochrone_overview.png','图 9　实际交互入站等时圈，着色范围为可达路网缓冲近似',16.0),(shots/'08_siting_overview.png','图 10　真实格网与候选设施计算的最大覆盖及服务范围结果',16.0)],
      '### 6.11 本地导出与独立GIS复核（P9）':[(shots/'15_local_export.png','图 11　实际浏览器本地结果导出与米制比例尺（真实数据不公开）',13.5)],
      '### 6.13 遥感历史水体与OSM邻水环境交叉核验（P11）':[(maps/'water_occurrence.png','图 12　真实历史水体出现频率和道路邻水参考（Source: EC JRC/Google；OSM；非实际灾害）',15.1)],
      '### 6.18 真实候选轮廓、政策筛选与本地交互验收（P16）':[(maps/'historical_route_scenario.png','图 14　历史滑坡面相交的F1明确教学闭路模拟（真实路线几何，非历史实际封路）',14.3),(exper/'history-p16-final/18_historical_scenario.png','图 15　实际本机WebGIS复现历史相交情景和两算法一致结果（模拟非实况）',14.3)],
      '## 7 运行、演示与学习总结':[(exper/'candidate-p16-final/19_candidate_baseline.png','图 16　真实本机WebGIS全部37候选，k=6/15分钟覆盖24.50%（教学模型）',14.3),(exper/'candidate-p16-final/20_candidate_strict.png','图 17　真实本机联合筛选29候选，k=6/15分钟覆盖23.21%，人口分母不变',14.3),(shots/'14_slope_risk_overlay.png','图 18　真实坡度栅格、易灾路段代理和水系环境的本机叠加展示',14.3),(exper/'coverage_curve.png','图 19　10 分钟阈值下 k=1～6 实际覆盖率曲线，分母固定',14.6)]}
    after_heading={'### 6.17 USGS 历史滑坡面编目、路网相交及情景复核（P15）':[(maps/'historical_inventory.png','图 13　真实2008历史滑坡编目与当前静态OSM路网（USGS GFDB及原始作者；非当前险情）',13.1)]}
    i=0
    while i<len(lines):
        x=lines[i].strip()
        if not x:i+=1;continue
        for path,cap,w in figures.get(x,[]):figure(d,path,cap,w)
        if x.startswith('#### '):d.add_heading(x[5:],3)
        elif x.startswith('### '):
            heading=d.add_heading(x[4:],2);bookmark(heading,bookmarks[x[4:]])
            for path,cap,w in after_heading.get(x,[]):figure(d,path,cap,w)
        elif x.startswith('## '):
            heading=d.add_heading(x[3:],1);bookmark(heading,bookmarks[x[3:]])
            if x=='## 摘要':heading.paragraph_format.page_break_before=True
        elif x.startswith('|'):
            group=[]
            while i<len(lines) and lines[i].strip().startswith('|'):
                row=[z.strip() for z in lines[i].strip().strip('|').split('|')];i+=1
                if all(re.fullmatch(r'[:\-]+',z or '-') for z in row):continue
                group.append(row)
            add_table(d,group);continue
        elif x.startswith('- '):paragraph(d,x[2:],'List Bullet',True)
        elif re.match(r'^\d+\. ',x):paragraph(d,x,no_indent=True)
        else:paragraph(d,x,no_indent=x.startswith('**关键词'))
        i+=1
    # Evidence index and a truthful division template, not fake student roles.
    heading=d.add_heading('附录 A　交付材料与验收索引',1);bookmark(heading,bookmarks[heading.text])
    add_table(d,[['交付材料','实际文件（项目根目录）','状态'],['原始数据与校验','data/raw/metadata.md、source_manifest.json','可追溯'],['空间数据库','data/processed/emergency_data.gpkg、graph_qa.json','实测'],['历史参考层','historical_hazards/；water_reference/；ground_failure_inventory/；candidate_review/（data/private_input/）','可选，不改变权重'],['算法与API源码','backend/app；pipeline','源码+测试'],['真实前端与截图','frontend/dist；experiments/outputs/e2e-p16-final/','实测生产构建'],['实验与验收','experiments/published/；docs/course_acceptance.md','原始需求逐项'],['答辩','20页PPT与逐页讲稿','完整，可编辑']],compact=True,widths=[4.3,9.1,3.0])
    heading=d.add_heading('附录 B　小组真实分工及指导审核（待组员填写）',1);bookmark(heading,bookmarks[heading.text])
    paragraph(d,'原始课程要求地学分析、算法实现、后端数据库、前端报告四类角色轮换。以下留空由实际小组核对贡献及答辩分工，不记录虚构个人经历。',no_indent=True)
    add_table(d,[['成员姓名/学号','实际承担及代码/材料佐证','答辩分工'],*[['待填','待填','待填'] for _ in range(7)]],compact=True,widths=[4.0,8.5,3.9])
    paragraph(d,'指导教师对选题/研究区/数据源的审核意见：待确认。课程最终格式、实际贡献与评定应由学生团队和授课教师按学校要求完成。',no_indent=True)
    out.parent.mkdir(parents=True,exist_ok=True);d.save(out);print(out)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=Path('.'));p.add_argument('--out',type=Path,default=Path('docs/private/实训报告_方案五_可编辑.docx'));p.add_argument('--page-map',type=Path);a=p.parse_args();main(a.root,a.out,json.loads(a.page_map.read_text(encoding='utf-8')) if a.page_map else None)
