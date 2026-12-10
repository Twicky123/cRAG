from pathlib import Path
import argparse
import json
import os
import shutil
import sys
import tempfile
import xml.etree.ElementTree as ET

parser = argparse.ArgumentParser(description='由集中標籤設定輸出有編號的 cRAG 架構圖與可編輯 draw.io。')
parser.add_argument('--labels', type=Path, default=Path(__file__).with_name('cRAG-diagram-labels.json'))
parser.add_argument('--out', type=Path, default=Path(__file__).parent)
parser.add_argument('--drawio-only', action='store_true', help='只輸出 draw.io 與標籤表，不產生 PNG / SVG')
args = parser.parse_args()
CONFIG = json.loads(args.labels.read_text(encoding='utf-8-sig'))
LABELS = CONFIG['nodes']
tags = [entry['tag'] for entry in LABELS.values()]
if len(tags) != len(set(tags)) or any(not isinstance(e['text'], str) or not e['text'].strip() for e in LABELS.values()):
    parser.error('方框 tag 必須唯一，text 不可留空。')

sys.path.insert(0, '/tmp/crag-fiqa-plotdeps')
os.environ['MPLCONFIGDIR'] = '/tmp/crag-fiqa-mplconfig'
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch, Ellipse, Arc
from matplotlib.font_manager import FontProperties

OUT = args.out.resolve()
OUT.mkdir(parents=True, exist_ok=True)
font_source = next((p for p in [Path('/mnt/c/Windows/Fonts/msjh.ttc'), Path('C:/Windows/Fonts/msjh.ttc')] if p.is_file()), None)
if font_source is None:
    parser.error('找不到 Microsoft JhengHei 字型；請在 font_source 設定可用中文字型。')
font_cache = Path(tempfile.gettempdir()) / 'crag-diagram-fonts' / 'msjh.ttc'
font_cache.parent.mkdir(parents=True, exist_ok=True)
if not font_cache.exists() or font_cache.stat().st_size != font_source.stat().st_size:
    shutil.copyfile(font_source, font_cache)
FONT = FontProperties(fname=str(font_cache))
plt.rcParams['svg.fonttype'] = 'none'
fig, ax = plt.subplots(figsize=(22, 14))
fig.patch.set_facecolor('white')
ax.set_xlim(0, 22)
ax.set_ylim(0, 14)
ax.axis('off')
fig.subplots_adjust(left=.015, right=.985, bottom=.02, top=.985)

P = {
 'gold': ('#fff8e5', '#cb9d38'),
 'blue': ('#eef5fd', '#4e83bd'),
 'green': ('#eff7e9', '#7d9f5c'),
 'purple': ('#f3eefb', '#79539e'),
 'red': ('#fff0ef', '#bd615d'),
 'gray': ('#f3f5f7', '#718095'),
}
nodes = {}
texts = []
node_data = {}
free_text = []
groups = []
edges = []
actors = []
node_text = {}
text_sequence = 0

def text(x, y, s, size=15, color='#17202c', weight='normal', ha='center', va='center', role='free'):
    global text_sequence
    if role == 'free':
        text_sequence += 1
        text_id = f'T{text_sequence:02}'
        if text_id in CONFIG.get('removed_text_ids', []):
            return None
        s = CONFIG.get('text_overrides', {}).get(text_id, s)
    item = ax.text(x, y, s, fontsize=size, fontproperties=FONT, color=color,
                   weight=weight, ha=ha, va=va, linespacing=1.32, zorder=8)
    texts.append(item)
    if role == 'free':
        free_text.append(dict(id=text_id,x=x, y=y, text=s, size=size, color=color, weight=weight, align=ha))
    return item

def group(x, y, w, h, title, color='#4d4d4d', fill='#ffffff', size=17):
    groups.append(dict(x=x,y=y,w=w,h=h,color=color,fill=fill))
    ax.add_patch(FancyBboxPatch((x,y),w,h,boxstyle='round,pad=0.015,rounding_size=.065',
                 linewidth=1,linestyle=(0,(4,3)),edgecolor=color,facecolor=fill,zorder=0))
    if title:
        text(x+.2,y+h-.3,title,size,weight='bold',ha='left')

def badge(name,x,y,w,h):
    if not CONFIG.get('show_tags', True):
        return
    tag = LABELS[name]['tag']
    stroke = P[node_data[name]['kind']][1]
    ax.add_patch(FancyBboxPatch((x+.04,y+h+.035),.56,.24,
                 boxstyle='round,pad=.015,rounding_size=.035',facecolor='white',
                 edgecolor=stroke,lw=.9,zorder=7))
    text(x+.32,y+h+.155,tag,9,color=stroke,weight='bold',role='badge')

def box(name,x,y,w,h,kind='blue',size=15):
    fill,stroke=P[kind]
    ax.add_patch(FancyBboxPatch((x,y),w,h,boxstyle='round,pad=0.018,rounding_size=.09',
                 linewidth=1.25,edgecolor=stroke,facecolor=fill,zorder=4))
    node_data[name]=dict(x=x,y=y,w=w,h=h,kind=kind,shape='box',size=size)
    node_text[name]=text(x+w/2,y+h/2,LABELS[name]['text'],size,role='node')
    badge(name,x,y,w,h)
    nodes[name]=(x,y,w,h)

def db(name,x,y,w,h,kind='purple',size=15):
    fill,stroke=P[kind]
    # Cylinder composed of a filled body, bottom arc and top ellipse.
    ax.add_patch(plt.Rectangle((x,y+.17),w,h-.34,facecolor=fill,edgecolor='none',zorder=4))
    ax.add_patch(Ellipse((x+w/2,y+.18),w,.36,facecolor=fill,edgecolor='none',zorder=4))
    ax.add_patch(Arc((x+w/2,y+.18),w,.36,theta1=180,theta2=360,color=stroke,lw=1.25,zorder=5))
    ax.plot([x,x],[y+.18,y+h-.18],color=stroke,lw=1.25,zorder=5)
    ax.plot([x+w,x+w],[y+.18,y+h-.18],color=stroke,lw=1.25,zorder=5)
    ax.add_patch(Ellipse((x+w/2,y+h-.18),w,.36,facecolor=fill,edgecolor=stroke,lw=1.25,zorder=6))
    node_data[name]=dict(x=x,y=y,w=w,h=h,kind=kind,shape='db',size=size)
    node_text[name]=text(x+w/2,y+h/2-.06,LABELS[name]['text'],size,role='node')
    badge(name,x,y,w,h)
    nodes[name]=(x,y,w,h)

def port(name,side):
    x,y,w,h=nodes[name]
    fraction=.5
    if isinstance(side,tuple):
        side,fraction=side
        assert 0<=fraction<=1
    return {'l':(x,y+h*fraction),'r':(x+w,y+h*fraction),
            't':(x+w*fraction,y+h),'b':(x+w*fraction,y)}[side]


def arrow(points,dashed=False,color='#3c424c',lw=1.35):
    edges.append(dict(points=points,dashed=dashed,color=color))
    # Orthogonal lines leave a clear arrowhead at the final segment.
    if len(points)>2:
        for a,b in zip(points[:-2],points[1:-1]):
            ax.plot([a[0],b[0]],[a[1],b[1]],color=color,lw=lw,
                    linestyle=(0,(4,3)) if dashed else '-',zorder=2)
    ax.add_patch(FancyArrowPatch(points[-2],points[-1],arrowstyle='-|>',mutation_scale=14,
                 linewidth=lw,color=color,linestyle=(0,(4,3)) if dashed else '-',
                 shrinkA=0,shrinkB=2,zorder=3))

def connect(a,b,sa='r',sb='l',via=(),**kw):
    arrow([port(a,sa),*via,port(b,sb)],**kw)

def actor(x,y,label='使用者'):
    actors.append(dict(x=x,y=y,label=label))
    ax.add_patch(Ellipse((x,y+.7),.28,.32,fill=False,lw=1.25,color='#303947',zorder=4))
    ax.plot([x,x],[y+.54,y+.07],color='#303947',lw=1.25,zorder=4)
    ax.plot([x-.26,x+.26],[y+.37,y+.37],color='#303947',lw=1.25,zorder=4)
    ax.plot([x-.23,x,x+.23],[y-.24,y+.07,y-.24],color='#303947',lw=1.25,zorder=4)
    text(x,y-.5,label,13,role='actor')



text(11,13.7,'cRAG 系統架構',22,weight='bold')
group(.4,9.55,21.2,3.4,'Step 1：既有知識庫的索引建置  /  Knowledge Ingestion',size=16)
box('corpus',.85,11.0,2.3,1.0,'gold',12)
box('parse',3.85,11.0,2.3,1.0,'blue',12)
box('chunk',6.85,11.0,2.8,1.0,'blue',12)
box('embed',10.35,11.0,2.65,1.0,'red',12)
box('fts',13.8,11.0,2.75,1.0,'green',12)
db('index',18.0,10.35,2.85,1.8,'purple',12)
box('indexing',6.85,9.85,6.15,.7,'green',11)
box('version',13.8,9.85,2.75,.7,'gray',9)
for a,b in [('corpus','parse'),('parse','chunk'),('chunk','embed')]:connect(a,b)
connect('chunk','fts',sa='t',sb='t',via=((8.25,12.3),(15.175,12.3)))
connect('embed','indexing',sa='b',sb='t',via=((11.675,10.78),(9.925,10.78)))
connect('indexing','index',sa='b',via=((9.925,9.7),(17.2,9.7),(17.2,11.25)))
connect('fts','index',sb='t',via=((17.0,11.5),(17.0,12.4),(19.425,12.4)))
connect('version','indexing',sa='l',sb='r')

group(.4,.55,15.45,8.65,'Step 2：問題／附件理解、知識庫檢索與上下文組合  /  Retrieval',size=15)
group(16.12,.55,5.48,8.65,'Step 3：生成  /  Generation',size=16)
actor(1.0,7.5)
box('query',1.8,7.35,2.6,1.0,'gold',12)
box('supervisor',7.2,7.3,3.75,1.1,'gold',11)
box('retrieval',12.0,7.3,3.1,1.1,'green',11)
box('attachments',.95,4.95,2.55,1.1,'gold',11)
box('dispatcher',3.95,4.95,2.55,1.1,'blue',12)
box('md',7.2,6.05,2.85,.65,'green',12)
box('pdf',7.2,5.0,2.85,.7,'green',10)
box('image',7.2,3.95,2.85,.7,'green',10)
box('rewrite',10.85,4.8,3.55,1.0,'green',12)
box('fusion',12.0,6.15,3.1,.65,'blue',10)
box('context',12.0,1.85,3.1,1.3,'green',11)
arrow([(1.33,7.85),port('query','l')])
connect('query','supervisor')
connect('supervisor','retrieval')
connect('index','retrieval',sa='b',sb='t',via=((19.425,9.4),(15.5,9.4),(15.5,9.15),(13.55,9.15)),color='#79539e')
connect('query','attachments',sa=('b',.25),sb='t',via=((2.45,6.65),(2.225,6.65)),dashed=True,color='#6886a3')
connect('attachments','dispatcher')
for key,y in [('md',6.375),('pdf',5.35),('image',4.3)]:
    connect('dispatcher',key,via=((6.8,5.5),(6.8,y)))
    connect(key,'rewrite',via=((10.45,y),(10.45,5.3)))
connect('rewrite','supervisor',sa='t',sb=('b',.75),via=((12.625,6.0),(11.35,6.0),(11.35,7.1),(10.0125,7.1)))
connect('retrieval','fusion',sa='b',sb='t')
connect('fusion','context',sa='r',sb='t',via=((15.55,6.475),(15.55,3.6),(13.55,3.6)))
connect('rewrite','context',sa='r',sb=('r',.18),via=((15.35,5.3),(15.35,2.084)),dashed=True,color='#6886a3')
text(4.5,6.6,'附件僅供本次問題理解\n解析結果不寫入 FiQA 索引',10,color='#667081')
text(13.3,4.25,'知識庫與附件\n分別保留引用標籤',10,color='#667081')

db('memory',1.05,1.2,3.6,1.5,'purple',11)
box('weights',5.1,1.05,3.6,1.2,'blue',11)
box('primary',9.2,2.25,2.25,.75,'green',10)
box('secondary',9.2,.9,2.25,.75,'gray',10)
box('system',5.35,2.8,3.1,.75,'gray',12)
connect('memory','weights',via=((4.85,1.95),(4.85,1.65)))
connect('weights','primary',via=((8.95,1.65),(8.95,2.625)))
connect('weights','secondary',via=((8.95,1.65),(8.95,1.275)))
connect('primary','context',sb=('l',.48),via=((11.7,2.625),(11.7,2.474)))
connect('secondary','context',sb='b',via=((13.55,1.275),))
connect('query','weights',sa=('b',.8),sb=('l',.8),via=((3.88,6.9),(.7,6.9),(.7,3.8),(4.75,3.8),(4.75,2.01)),dashed=True,color='#6886a3',lw=1.1)
connect('system','context',sb=('l',.82),via=((8.9,3.175),(8.9,3.5),(11.6,3.5),(11.6,2.916)))
connect('weights','supervisor',sa=('t',.65),sb=('b',.25),via=((7.44,2.5),(4.95,2.5),(4.95,3.7),(6.65,3.7),(6.65,7.05),(8.1375,7.05)),dashed=True,color='#6886a3')
connect('supervisor','context',sa='t',sb=('l',.98),via=((9.075,8.7),(11.1,8.7),(11.1,6.1),(10.65,6.1),(10.65,3.75),(11.85,3.75),(11.85,3.124)),dashed=True,color='#6886a3',lw=.9)
box('llm',16.8,6.9,4.1,1.25,'red',13)
box('save',16.8,4.45,4.1,1.25,'blue',12)
box('answer',16.8,1.75,4.1,1.3,'gold',12)
connect('context','llm',via=((15.8,2.5),(15.8,7.525)))
connect('llm','save',sa='b',sb='t')
connect('save','answer',sa='b',sb='t')
connect('save','memory',sa='l',sb='b',via=((16.45,5.075),(16.45,.85),(2.85,.85)),dashed=True,color='#6886a3')
text(11,.19,'Memory 門檻：cosine 0.70；主要配額 80%，次要配額上限 20%。附件與知識庫原文分開保存。',9,color='#667081')

def export_drawio():
    scale = 96
    def xy(p):
        return (round(p[0]*scale,2), round((14-p[1])*scale,2))
    root = ET.Element('mxfile', host='app.diagrams.net', compressed='false')
    diagram = ET.SubElement(root,'diagram',id='crag-architecture',name='cRAG 三步驟架構')
    model = ET.SubElement(diagram,'mxGraphModel',dx='2112',dy='1344',grid='1',gridSize='10',
                          guides='1',connect='1',arrows='1',page='1',pageScale='1',
                          pageWidth='2112',pageHeight='1344',math='0',shadow='0')
    cells=ET.SubElement(model,'root')
    ET.SubElement(cells,'mxCell',id='0')
    ET.SubElement(cells,'mxCell',id='1',parent='0')
    def vertex(parent,id,x,y,w,h,value='',style=''):
        cell=ET.SubElement(parent,'mxCell',id=id,value=value,style=style,vertex='1',parent='1')
        ET.SubElement(cell,'mxGeometry',x=str(round(x,2)),y=str(round(y,2)),
                      width=str(round(w,2)),height=str(round(h,2)),attrib={'as':'geometry'})
        return cell
    for i,g in enumerate(groups,1):
        vertex(cells,f'group-{i}',g['x']*scale,(14-g['y']-g['h'])*scale,g['w']*scale,g['h']*scale,
               style=f'rounded=1;arcSize=2;dashed=1;fillColor={g["fill"]};strokeColor={g["color"]};connectable=0;')
    def endpoint(point):
        px,py=point
        for key,n in node_data.items():
            if n['x']-1e-4<=px<=n['x']+n['w']+1e-4 and n['y']-1e-4<=py<=n['y']+n['h']+1e-4:
                border=min(abs(px-n['x']),abs(px-n['x']-n['w']),abs(py-n['y']),abs(py-n['y']-n['h']))
                if border<1e-4:
                    return LABELS[key]['tag'],(px-n['x'])/n['w'],1-(py-n['y'])/n['h']
        return None
    for i,e in enumerate(edges,1):
        points=e['points']; source=endpoint(points[0]); target=endpoint(points[-1])
        style=f'edgeStyle=none;rounded=0;endArrow=block;endFill=1;strokeColor={e["color"]};strokeWidth=1.5;'
        if e['dashed']: style+='dashed=1;'
        attrs={'id':f'E{i:02}','edge':'1','parent':'1'}
        for item,side in [(source,'source'),(target,'target')]:
            if item:
                attrs[side]=item[0]
                prefix='exit' if side=='source' else 'entry'
                style+=f'{prefix}X={item[1]:.5f};{prefix}Y={item[2]:.5f};{prefix}Dx=0;{prefix}Dy=0;'
        attrs['style']=style
        cell=ET.SubElement(cells,'mxCell',attrs)
        geom=ET.SubElement(cell,'mxGeometry',relative='1',attrib={'as':'geometry'})
        for point,side,item in [(points[0],'sourcePoint',source),(points[-1],'targetPoint',target)]:
            if not item:
                px,py=xy(point); ET.SubElement(geom,'mxPoint',x=str(px),y=str(py),attrib={'as':side})
        if len(points)>2:
            array=ET.SubElement(geom,'Array',attrib={'as':'points'})
            for point in points[1:-1]:
                px,py=xy(point); ET.SubElement(array,'mxPoint',x=str(px),y=str(py))
    for name,n in node_data.items():
        label=LABELS[name]; fill,stroke=P[n['kind']]
        obj=ET.SubElement(cells,'object',id=label['tag'],label=label['text'],
                          node_key=name,stage=label['stage'],annotation=label.get('annotation',''),tags=label['tag'])
        shape='shape=cylinder3;boundedLbl=1;backgroundOutline=1;size=18;' if n['shape']=='db' else 'rounded=1;arcSize=8;'
        cell=ET.SubElement(obj,'mxCell',style=shape+f'whiteSpace=wrap;html=0;fillColor={fill};strokeColor={stroke};fontFamily=Microsoft JhengHei;fontSize={n["size"]*4/3:.1f};spacing=5;',vertex='1',parent='1')
        ET.SubElement(cell,'mxGeometry',x=str(n['x']*scale),y=str((14-n['y']-n['h'])*scale),
                      width=str(n['w']*scale),height=str(n['h']*scale),attrib={'as':'geometry'})
        if CONFIG.get('show_tags', True):
            badge_cell=ET.SubElement(cells,'mxCell',id=label['tag']+'-tag',value=label['tag'],vertex='1',
                        parent=label['tag'],connectable='0',style=f'rounded=1;html=0;fillColor=#ffffff;strokeColor={stroke};fontColor={stroke};fontSize=12;fontStyle=1;movable=0;resizable=0;editable=0;')
            ET.SubElement(badge_cell,'mxGeometry',x='4',y='-26',width='54',height='23',attrib={'as':'geometry'})
    for i,t in enumerate(free_text,1):
        x,y=xy((t['x'],t['y']))
        width=1450 if len(t['text'])>55 else 1160 if t['size']>=17 else 720
        left=x if t['align']=='left' else x-width if t['align']=='right' else x-width/2
        vertex(cells,t['id'],left,y-32,width,64,t['text'],
               f'text;html=0;whiteSpace=wrap;align={t["align"]};verticalAlign=middle;fontFamily=Microsoft JhengHei;fontSize={t["size"]*4/3:.1f};fontColor={t["color"]};fontStyle={1 if t["weight"]=="bold" else 0};')
    for i,a in enumerate(actors,1):
        x,y=xy((a['x']-.3,a['y']+.86))
        vertex(cells,f'actor-{i}',x,y,.6*scale,1.1*scale,a['label'],
               'shape=umlActor;html=0;verticalLabelPosition=bottom;verticalAlign=top;fillColor=none;strokeColor=#303947;fontFamily=Microsoft JhengHei;fontSize=16;')
    ET.indent(root,space='  ')
    file=OUT/'cRAG-system-architecture.drawio'
    ET.ElementTree(root).write(file,encoding='utf-8',xml_declaration=True)
    # Keep literal labels in one source; the Markdown is a readable batch-edit sheet.
    rows=['# cRAG 架構圖標籤與批次修改表','','識別碼僅供註解對應，不顯示在圖上。修改 JSON 的 text 後重新產圖；annotation 保存意見。','','| 編號 | 區塊 | 目前文字（↵ 表示換行） | 標註／修改意見 |','|---|---|---|---|']
    for n in LABELS.values():
        rows.append('| '+n['tag']+' | '+n['stage']+' | '+n['text'].replace('\n',' ↵ ').replace('|','\\|')+' | '+n.get('annotation','').replace('\n',' ↵ ').replace('|','\\|')+' |')
    rows.extend(['','可一次提供修改：','','```text','A06：改成「FTS5 倒排索引；BM25 關鍵字檢索」','B04：改成「混合檢索：HNSW + BM25」','C01：保留模型名稱，增加說明','```',''])
    (OUT/'cRAG-labels.md').write_text('\n'.join(rows),encoding='utf-8')
    print(f'Editable draw.io: {len(node_data)} tagged nodes; {len(edges)} connectors; label sheet exported.')

if set(node_data)!=set(LABELS):
    raise ValueError('標籤設定與圖中方框不一致：'+str(set(node_data)^set(LABELS)))
if args.drawio_only:
    export_drawio()
    plt.close(fig)
    raise SystemExit(0)

# Fit custom labels inside their nodes, then verify canvas and label bounds.
fig.canvas.draw()
renderer=fig.canvas.get_renderer()
for name,item in node_text.items():
    n=node_data[name]
    bounds=item.get_window_extent(renderer)
    x0,y0=ax.transData.transform((n['x']+.08,n['y']+.08))
    x1,y1=ax.transData.transform((n['x']+n['w']-.08,n['y']+n['h']-.08))
    ratio=min(1,(x1-x0)/bounds.width,(y1-y0)/bounds.height)
    if ratio<1:
        size=item.get_fontsize()*ratio*.98
        if size<8:
            raise ValueError(LABELS[name]['tag']+' 文字太長，請用換行分段。')
        item.set_fontsize(size)
        n['size']=size
fig.canvas.draw()
renderer=fig.canvas.get_renderer()
outside=[]
canvas=fig.bbox
for item in texts:
    b=item.get_window_extent(renderer)
    if b.x0<canvas.x0 or b.y0<canvas.y0 or b.x1>canvas.x1 or b.y1>canvas.y1:
        outside.append(item.get_text())
assert not outside, outside
fig.savefig(OUT/'cRAG-system-architecture-labeled.png',dpi=180,facecolor='white')
fig.savefig(OUT/'cRAG-system-architecture-labeled.svg',facecolor='white')
export_drawio()
plt.close(fig)
print('Numbered PNG / text-editable SVG exported. All text remains inside the canvas.')
