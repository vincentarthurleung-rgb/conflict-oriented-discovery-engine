"""Atlas development review routes: existing login/session, explicit scope, CSRF."""
from flask import request, jsonify, Response, redirect
from code_engine.system_b.persistence.database import session_scope
from code_engine.system_b.persistence.services import research_review_service as service
from code_engine.system_b.persistence.services.review_service import StaleAnnotationRevision
import secrets

def register(app, db_factory, identity, csrf):
    @app.route("/api/research-runs/<item_id>", methods=["GET", "POST"])
    def research_review(item_id):
        if db_factory is None: return jsonify(error="database_required"), 403
        if not identity().get("authenticated") or identity().get("role") != "owner":
            return jsonify(error="authenticated_owner_required"), 403
        if request.method == "POST" and not secrets.compare_digest(request.headers.get("X-CSRF-Token", ""), csrf()):
            return jsonify(error="csrf_token_invalid"), 403
        try:
            with session_scope(db_factory) as session:
                if request.method == "POST":
                    service.require_scope(session)
                    if session.bind.dialect.name == "sqlite":
                        session.connection().exec_driver_sql("BEGIN IMMEDIATE")
                value = service.detail(session, item_id, identity()) if request.method == "GET" else service.save_assessment(
                    session, item_id, identity(), request.get_json(silent=True) or {})
            return jsonify(value)
        except PermissionError as error: return jsonify(error=str(error)), 403
        except KeyError as error: return jsonify(error=str(error)), 404
        except StaleAnnotationRevision as error: return jsonify(error=str(error)), 409
        except (ValueError, TypeError) as error: return jsonify(error=str(error)), 400

    @app.route("/owner/research-run/<item_id>")
    def research_review_page(item_id):
        if not identity().get("authenticated"): return redirect("/login")
        if identity().get("role") != "owner": return Response("Owner required", 403)
        return Response(PAGE, mimetype="text/html")

PAGE = r"""<!doctype html><html lang="zh"><meta charset="utf-8">
<title>C.O.D.E. 开发科研审核</title><link rel="stylesheet" href="/style.css">
<style>html,body{height:auto!important;min-height:100%;overflow:auto!important}body{display:block!important}main{box-sizing:border-box;min-width:0}pre{max-width:100%;overflow:auto}summary{overflow-wrap:anywhere;cursor:pointer}details{margin:12px 0}textarea,select{max-width:100%}table{font-size:14px}</style>
<main style="max-width:1100px;margin:36px auto;padding:24px">
<h1>单 Case 科研审核</h1><p>DEVELOPMENT_ASSESSMENT · 不产生 Gold 或正式科学准入</p>
<p id="message"></p><h2>科研问题</h2><p id="question"></p><details><summary>原始执行报告与版本记录</summary><pre id="report" style="white-space:pre-wrap;max-height:600px;overflow:auto"></pre></details>
<h2>提取资产与上下文（候选）</h2><div id="assets"></div><h2>B3 观察适用性与来源</h2><div id="b3"></div><h2>B4 命题比较（候选，非正式资格）</h2><div id="b4"></div><h2>L2.5 / L3 / L4 实际资格与执行</h2><pre id="formal" style="white-space:pre-wrap"></pre><h2>Owner 纠错与备注（开发意见，不签发科学权限）</h2><div id="candidate_notes"></div><h2>Owner 评判</h2><form id="form"><div id="fields"></div>
<label>总体判断<select id="label"></select></label><p><label>备注<textarea id="notes" rows="4"></textarea></label></p>
<label>来源绑定（可多选）<select id="refs" multiple size="8" style="width:100%"></select></label><h3>选中来源的原始内容</h3><pre id="evidence" style="white-space:pre-wrap;max-height:450px;overflow:auto"></pre>
<p><button>保存开发评判</button></p></form><h2>评判历史</h2><pre id="history"></pre></main>
<script>
let data, token, revision=0, candidateBindings=[];
const id=location.pathname.split('/').pop(), api='/api/research-runs/'+encodeURIComponent(id);
const el=x=>document.getElementById(x);
function select(node,labels,value){node.replaceChildren();labels.forEach(x=>{let o=document.createElement('option');o.value=x;o.textContent=x;node.append(o)});node.value=value||'NOT_ASSESSABLE'}
async function load(){
let session=await (await fetch('/api/session')).json();token=session.csrf_token;
let r=await fetch(api);data=await r.json();if(!r.ok)throw Error(data.error);
el('question').textContent=data.report.question;el('report').textContent=JSON.stringify({...data.report,artifacts:data.report.artifacts.map(({path,sha256})=>({path,sha256}))},null,2);el('history').textContent=JSON.stringify(data.history,null,2);
revision=data.assessment?.revision||0;
const inv=data.report.evidence_inventory||{};
function box(parent,title,value){let d=document.createElement('details'),s=document.createElement('summary'),p=document.createElement('pre');s.textContent=title;p.textContent=JSON.stringify(value,null,2);p.style.whiteSpace='pre-wrap';d.append(s,p);parent.append(d)}
el('assets').replaceChildren();['extraction_assets','context_assets','joint_extraction_v2'].forEach(k=>{if(inv[k])box(el('assets'),k,inv[k])});
const axisNames={biological_entity:'生物对象',intervention:'干预／暴露',contrast:'实验对比',endpoint:'测量终点',assay:'测量方法',system:'实验体系',conditions:'实验条件',source_support:'来源支持'};
function table(parent,heads,rows){let t=document.createElement('table');t.style.cssText='width:100%;table-layout:fixed;border-collapse:collapse';let tr=document.createElement('tr');heads.forEach(h=>{let th=document.createElement('th');th.textContent=h;tr.append(th)});t.append(tr);rows.forEach(values=>{let tr=document.createElement('tr');values.forEach(value=>{let td=document.createElement('td');td.style.cssText='vertical-align:top;overflow-wrap:anywhere;border-bottom:1px solid #ddd;padding:8px';if(value instanceof Node)td.append(value);else td.textContent=value??'UNKNOWN';tr.append(td)});t.append(tr)});parent.append(t)}
function quotes(refs,spans){let node=document.createElement('div');if(!refs?.length)node.textContent='未提供可核验引用';(refs||[]).forEach(id=>{let span=(spans||[]).find(s=>s.evidence_span_id===id);box(node,id,span||{status:'UNKNOWN_REFERENCE'})});return node}
function observation(r){let d=document.createElement('details'),s=document.createElement('summary');s.textContent=r.scope_identity+' · '+r.decision+' · '+r.assessment_state;d.append(s);let p=document.createElement('p');p.textContent=(r.source_identity?.pmcid||'UNKNOWN')+' · SHA-256: '+r.source_content_sha256+' · '+r.reason;d.append(p);table(d,['问题维度','问题范围','来源值与判断','原文证据'],(r.dimension_assessments||[]).map(x=>[x.dimension,x.question_value,(x.source_value||'UNKNOWN')+' · '+x.assessment,quotes(x.evidence_refs,r.evidence_spans)]));box(d,'全部来源字段、未知项和原文坐标',r);el('b3').append(d)}
function pairView(pair){let d=document.createElement('details'),s=document.createElement('summary');s.textContent=pair.pair_id+' · '+pair.alignment+' · '+pair.qualification;d.append(s);let props=(inv.comparison.propositions||[]).filter(p=>pair.proposition_keys.includes(p.key));table(d,['语义轴','候选判断','判断依据','双方原文'],(pair.axes||[]).map(x=>{let ev=document.createElement('div');props.forEach(p=>{let title=document.createElement('p');title.textContent=p.publication.pmcid+' · '+p.source_content_sha256;ev.append(title,quotes(x[p.key===pair.proposition_keys[0]?'evidence_refs_a':'evidence_refs_b'],p.source_evidence))});return [axisNames[x.dimension]||x.dimension,x.decision,x.reason,ev]}));box(d,'测量／对照问题、条件差异与资格阻断',{pair,propositions:props});el('b4').append(d)}
el('b3').replaceChildren();el('b4').replaceChildren();el('candidate_notes').replaceChildren();candidateBindings=[];
(inv.observation_applicability?.rows||[]).forEach(r=>{observation(r);candidateBindings.push([r.scope_identity,r.source_content_sha256])});
(inv.comparison?.pairs||[]).forEach(pair=>{
pairView(pair);
// Pair revision is supplied by the server; notes are checked against exact report bytes.
candidateBindings.push([pair.pair_id,data.candidate_revisions?.[pair.pair_id]])});
el('formal').textContent=JSON.stringify(inv.formal_dispatch||{status:'NOT_EXECUTED',reason:'No actual qualification artifact'},null,2);
const prior=data.assessment?.structured_fields?.candidate_notes||[];
candidateBindings.forEach(([cid,sha],i)=>{let l=document.createElement('label'),t=document.createElement('textarea');l.textContent=cid+'（纠错建议，不改写原文）';t.id='candidate_note_'+i;t.rows=2;t.style.width='100%';t.value=prior.find(x=>x.candidate_id===cid)?.note||'';el('candidate_notes').append(l,t)});
let fields=data.assessment?.structured_fields||{};
el('fields').replaceChildren();data.rubric.forEach(k=>{let l=document.createElement('label');l.textContent=k+' ';
let s=document.createElement('select');s.id='score_'+k;select(s,data.labels,fields.scores?.[k]);l.append(s);el('fields').append(l,document.createElement('br'))});
select(el('label'),data.labels,data.assessment?.final_label);el('notes').value=data.assessment?.notes||'';
el('refs').replaceChildren();data.report.artifacts.forEach(a=>{let o=document.createElement('option');o.value=a.sha256;o.textContent=a.path+' · '+a.sha256.slice(0,12);o.selected=(fields.source_refs||[]).includes(a.sha256);el('refs').append(o)});
el('refs').onchange=()=>{el('evidence').textContent=Array.from(el('refs').selectedOptions).map(o=>{let a=data.report.artifacts.find(a=>a.sha256===o.value);return a.path+'\n'+a.utf8}).join('\n\n')};el('refs').onchange();
}
el('form').onsubmit=async e=>{e.preventDefault();let scores={};data.rubric.forEach(k=>scores[k]=el('score_'+k).value);
let r=await fetch(api,{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':token},
body:JSON.stringify({expected_revision:revision,final_label:el('label').value,scores,notes:el('notes').value,
source_refs:Array.from(el('refs').selectedOptions).map(x=>x.value),candidate_notes:candidateBindings.flatMap(([candidate_id,source_revision_sha256],i)=>{let note=el('candidate_note_'+i).value.trim();return note?[{candidate_id,source_revision_sha256,note}]:[]})})});
let x=await r.json();el('message').textContent=r.ok?'开发评判已保存':x.error;if(r.ok)await load();};
load().catch(e=>el('message').textContent=e.message);
</script></html>"""
