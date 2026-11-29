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
<main style="max-width:1100px;margin:36px auto;padding:24px">
<h1>单 Case 科研审核</h1><p>DEVELOPMENT_ASSESSMENT · 不产生 Gold 或正式科学准入</p>
<p id="message"></p><h2>科研问题与真实执行报告</h2><pre id="report" style="white-space:pre-wrap;max-height:600px;overflow:auto"></pre>
<h2>Owner 评判</h2><form id="form"><div id="fields"></div>
<label>总体判断<select id="label"></select></label><p><label>备注<textarea id="notes" rows="4"></textarea></label></p>
<label>来源绑定（可多选）<select id="refs" multiple size="8" style="width:100%"></select></label><h3>选中来源的原始内容</h3><pre id="evidence" style="white-space:pre-wrap;max-height:450px;overflow:auto"></pre>
<p><button>保存开发评判</button></p></form><h2>评判历史</h2><pre id="history"></pre></main>
<script>
let data, token, revision=0;
const id=location.pathname.split('/').pop(), api='/api/research-runs/'+encodeURIComponent(id);
const el=x=>document.getElementById(x);
function select(node,labels,value){node.replaceChildren();labels.forEach(x=>{let o=document.createElement('option');o.value=x;o.textContent=x;node.append(o)});node.value=value||'NOT_ASSESSABLE'}
async function load(){
let session=await (await fetch('/api/session')).json();token=session.csrf_token;
let r=await fetch(api);data=await r.json();if(!r.ok)throw Error(data.error);
el('report').textContent=JSON.stringify({...data.report,artifacts:data.report.artifacts.map(({path,sha256})=>({path,sha256}))},null,2);el('history').textContent=JSON.stringify(data.history,null,2);
revision=data.assessment?.revision||0;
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
source_refs:Array.from(el('refs').selectedOptions).map(x=>x.value)})});
let x=await r.json();el('message').textContent=r.ok?'开发评判已保存':x.error;if(r.ok)await load();};
load().catch(e=>el('message').textContent=e.message);
</script></html>"""
