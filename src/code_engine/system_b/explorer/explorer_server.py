"""Flask application for authenticated C.O.D.E. Atlas previews."""
from __future__ import annotations
import logging
import os
import secrets
import hashlib
import json
from functools import wraps
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from flask import Flask,Response,jsonify,redirect,request,send_from_directory,session,url_for
from werkzeug.security import check_password_hash
from .auth import PUBLIC_REGISTER_ERROR,LoginLimiter,find_usable_invite,hash_password,load_user_store,utc_now_iso,validate_display_name,validate_password_strength,validate_username,write_user_store
from .explorer_api import ExplorerAPI
from code_engine.system_b.persistence.database import ATLAS_SCHEMA_HEAD, create_atlas_engine, database_url as resolve_database_url, session_factory, session_scope, sqlite_health
from code_engine.system_b.persistence.models import Annotation, Assignment, EvaluationProject, ReviewItem, User, UserOnboardingAcknowledgement
from code_engine.system_b.persistence.services.adjudication_service import adjudication_detail, adjudication_queue, adjudication_summary, submit_adjudication
from code_engine.system_b.persistence.services.admin_service import admin_bulk_update_users, admin_change_role, admin_create_invite, admin_create_user, admin_invites, admin_issue_reset_link, admin_overview, admin_pilot_preview, admin_projects, admin_quality, admin_revoke_sessions, admin_set_invite_enabled, admin_update_user, admin_user_workload, admin_users
from code_engine.system_b.persistence.services.assignment_service import AssignmentStrategyNotSupported, assignment_batch_preview, assignment_capability, create_assignment_batch, create_project_with_assignments, my_assignments, my_batches, my_progress, my_review_items, my_review_metrics, my_review_workspace, operations_batches
from code_engine.system_b.persistence.services.auth_service import AuthError, authenticate_user, change_password, complete_password_reset, identity_from_user, load_identity, register_with_invite
from code_engine.system_b.persistence.services.evaluation_service import evaluation_readiness, run_evaluation
from code_engine.system_b.persistence.services.gold_service import freeze_gold, gold_candidates, gold_readiness, supersede_gold
from code_engine.system_b.persistence.services.owner_service import correct_empty_pilot_project_namespace, owner_adjudication_status, owner_audit_events, owner_change_role, owner_create_invite, owner_create_user, owner_invite_usage, owner_invites, owner_issue_reset_link, owner_issue_temporary_password, owner_overview, owner_people, owner_pilot_preview, owner_projects, owner_quality_alerts, owner_revoke_sessions, owner_set_invite_enabled, owner_system_state, owner_update_user, owner_users, serialize_user
from code_engine.system_b.annotation_schemas import SchemaValidationError, get_schema, schema_for_item_type
from code_engine.system_b.persistence.services.review_service import StaleAnnotationRevision, annotation_to_dict, import_review_items, metrics as db_metrics, review_item_to_dict, save_annotation
from sqlalchemy import select
from code_engine.system_b.authorization import CREATABLE_ROLES, has_capability, landing_path, navigation_for, normalize_role, page_allowed, role_capabilities

LOG=logging.getLogger("code_engine.atlas.security")
WARNING_PUBLIC_PREVIEW_HTTP = (
    "WARNING: --public-preview is enabled but the server is likely running on HTTP. "
    "Secure session cookies require HTTPS. Login and session functionality will not work over HTTP. "
    "Use --no-auth for local testing over HTTP, or configure HTTPS for public-preview."
)
LOGIN_ERROR="用户名或密码错误，或账号不可用。"
ROLE_ALLOWED_MODES={"owner":["pharma","reviewer","developer"],"admin":["pharma"],"developer":["pharma","developer"],"reviewer":["pharma","reviewer"],"adjudicator":["pharma"],"researcher":["pharma"],"pharma":["pharma"]}
DEBUG_FIELDS={"source_file","source_line","bundle_path","display_priority_score","display_priority_score_v2","priority_score","backing_triple_id","noise_risk_score","chain_noise_risk_score","validator_annotations","validator_details","raw_json","raw","bridge_provenance","fulltext_provenance"}
LOGIN_HTML="""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>C.O.D.E. Atlas Login</title><link rel="stylesheet" href="/style.css"></head><body class="login-page"><main class="login-card"><h1>C.O.D.E. Atlas</h1><h2>Biomedical Evidence &amp; Mechanism Explorer</h2><p>Public preview access is restricted.</p>{error}<form method="post"><input type="hidden" name="csrf_token" value="{csrf}"><label>Username<input name="username" autocomplete="username" required></label><label>Password<input type="password" name="password" autocomplete="current-password" required></label><button class="button" type="submit">Sign in</button></form><p id="registration-link" class="muted" hidden>没有账号？<a href="/register">使用邀请码注册</a></p><script>fetch('/api/registration-config').then(function(r){{return r.json()}}).then(function(x){{if(x.allow_registration)document.getElementById('registration-link').hidden=false}}).catch(function(){{}})</script>{warning}</main></body></html>"""
REGISTER_HTML="""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>C.O.D.E. Atlas Register</title><link rel="stylesheet" href="/style.css"></head><body class="login-page"><main class="login-card"><h1>邀请码注册</h1><h2>C.O.D.E. Atlas</h2><p>注册仅面向收到邀请码的审核人员。注册成功后请返回登录页登录。</p><div id="register-message"></div><form id="register-form"><input type="hidden" name="csrf_token" value="{csrf}"><label>用户名<input name="username" autocomplete="username" minlength="3" maxlength="32" pattern="[A-Za-z0-9_.-]{{3,32}}" required></label><label>显示名<input name="display_name" autocomplete="name" minlength="1" maxlength="80" required></label><label>密码<input type="password" name="password" autocomplete="new-password" minlength="12" required></label><label>确认密码<input type="password" name="confirm_password" autocomplete="new-password" minlength="12" required></label><label>邀请码<input name="invite_code" autocomplete="off" required></label><button class="button" type="submit">注册</button><a class="button-sm" href="/login">返回登录</a></form><script>fetch('/api/registration-config').then(function(r){{return r.json()}}).then(function(x){{if(!x.allow_registration)location.href='/login'}});var invite=new URLSearchParams(location.search).get('invite');if(invite)document.querySelector('[name=invite_code]').value=invite;document.getElementById('register-form').addEventListener('submit',async function(e){{e.preventDefault();var f=e.target,b=f.querySelector('button'),m=document.getElementById('register-message');if(f.password.value!==f.confirm_password.value){{m.innerHTML='<p class="error">注册失败，请检查信息或联系管理员</p>';return}}b.disabled=true;m.textContent='';try{{var r=await fetch('/api/register',{{method:'POST',headers:{{'Content-Type':'application/json','X-CSRF-Token':f.csrf_token.value}},body:JSON.stringify({{username:f.username.value,display_name:f.display_name.value,password:f.password.value,confirm_password:f.confirm_password.value,invite_code:f.invite_code.value}})}});var data=await r.json();if(r.ok){{m.innerHTML='<p class="badge saved-indicator">注册成功，请登录</p>';f.reset()}}else{{m.innerHTML='<p class="error">'+(data.error||'注册失败，请检查信息或联系管理员')+'</p>'}}}}catch(err){{m.innerHTML='<p class="error">注册失败，请检查信息或联系管理员</p>'}}finally{{b.disabled=false}}}})</script></main></body></html>"""

def create_app(display_kg_root,review_root=None,*,require_auth=False,users_file=None,secret_key=None,public_preview=False,allow_registration=False,max_failed_attempts=5,lockout_seconds=300,testing=False,database_url=None,require_database=False,legacy_json_readonly=False,candidate_review_fixture_staging=False):
    if public_preview:require_auth=True
    if public_preview and not secret_key:raise ValueError("ATLAS_SECRET_KEY is required in --public-preview mode")
    db_engine=None;db_factory=None
    if candidate_review_fixture_staging and (not testing or not require_auth or not database_url):
        raise ValueError("candidate_review_requires_authenticated_explicit_test_database")
    if database_url or require_database:
        db_engine=create_atlas_engine(resolve_database_url(database_url));db_factory=session_factory(db_engine)
        health=sqlite_health(db_engine)
        if require_database and health.get("schema_version")!=ATLAS_SCHEMA_HEAD:raise RuntimeError("Atlas database is not migrated to head")
        if candidate_review_fixture_staging:
            from code_engine.system_b.persistence.services.candidate_review_staging import SESSION_KEY, require_staging
            db_factory.configure(info={SESSION_KEY:True})
            with session_scope(db_factory) as dbs:require_staging(dbs)
        if review_root and not legacy_json_readonly:
            with session_scope(db_factory) as dbs:import_review_items(dbs,review_root,namespace="test" if not require_auth else "production")
    if require_auth and not db_factory and (not users_file or not Path(users_file).is_file()):raise FileNotFoundError("Authentication requires an existing --users-file")
    store=load_user_store(users_file) if require_auth and users_file and (not db_factory or legacy_json_readonly) else {"users":{},"invites":[]};users=store["users"];invites=store["invites"];users_file_path=Path(users_file) if users_file else None;api=ExplorerAPI(display_kg_root,review_root);static=Path(__file__).parent/"static"
    app=Flask(__name__,static_folder=None);app.secret_key=secret_key or secrets.token_urlsafe(48);app.config.update(TESTING=testing,SESSION_COOKIE_HTTPONLY=True,SESSION_COOKIE_SAMESITE="Lax",SESSION_COOKIE_SECURE=bool(public_preview))
    limiter=LoginLimiter(max_failed_attempts,lockout_seconds);register_limiter=LoginLimiter(max_failed_attempts,lockout_seconds);app.extensions["atlas_api"]=api;app.extensions["atlas_limiter"]=limiter;app.extensions["atlas_register_limiter"]=register_limiter;app.extensions["atlas_db_engine"]=db_engine;app.extensions["atlas_db_factory"]=db_factory
    def db_identity():
        if not db_factory or not require_auth:return None
        with session_scope(db_factory) as dbs:return load_identity(dbs,session.get("atlas_user_id"),session.get("atlas_session_version"))
    def legacy_session_user():return session.get("atlas_user") or None
    def authenticated():
        if not require_auth:return True
        if db_factory and not legacy_json_readonly:return bool(db_identity())
        return bool(legacy_session_user())
    def current_role():
        if not require_auth:return "developer"
        if db_factory and not legacy_json_readonly:
            ident=db_identity() or {}
            return normalize_role(ident.get("role"))
        user=legacy_session_user() or {}
        return normalize_role(user.get("role"))
    def allowed_modes_for_role(role):return ROLE_ALLOWED_MODES.get(normalize_role(role),ROLE_ALLOWED_MODES["researcher"])
    def task_summary(identity=None):
        summary={"review_pending":0,"review_deferred":0,"review_completed":0,"adjudication_assigned":0,"adjudication_pending":0}
        ident=identity or current_identity()
        if not db_factory or not ident.get("authenticated") or not ident.get("user_id"):return summary
        with session_scope(db_factory) as dbs:
            assignments=dbs.execute(select(Assignment).where(Assignment.reviewer_user_id==ident.get("user_id"))).scalars().all()
            for row in assignments:
                if row.assignment_role in {"primary","secondary","expert"}:
                    if row.status in {"assigned","in_progress"}:summary["review_pending"]+=1
                    elif row.status=="revisit":summary["review_deferred"]+=1
                    else:summary["review_completed"]+=1
                elif row.assignment_role=="adjudicator":summary["adjudication_assigned"]+=1
            if ident.get("role") in {"adjudicator","reviewer"}:
                summary["adjudication_pending"]=len(adjudication_queue(dbs,identity=ident))
        return summary
    def allowed_workspaces_for_role(role, tasks=None):
        capabilities=role_capabilities(role);allowed=["discover","library"]
        if capabilities.get("review_assigned_items"):allowed.append("review")
        if capabilities.get("adjudicate_assigned_items") or (normalize_role(role)=="reviewer" and (tasks or {}).get("adjudication_assigned")):allowed.append("adjudication")
        if capabilities.get("view_developer_console"):allowed.append("console")
        if capabilities.get("manage_pilot_projects"):allowed.append("admin")
        if capabilities.get("manage_governance"):allowed.extend(["owner","evaluation"])
        return allowed
    def can_view_debug():return not require_auth or has_capability(current_role(),"view_developer_console")
    def can_use_review():return not require_auth or has_capability(current_role(),"review_assigned_items")
    def can_use_adjudication():
        if not require_auth:return True
        if has_capability(current_role(),"adjudicate_assigned_items"):return True
        return current_role()=="reviewer" and task_summary().get("adjudication_assigned",0)>0
    def can_use_dev():return not require_auth or has_capability(current_role(),"view_developer_console")
    def can_use_admin():return require_auth and current_role()=="admin"
    def can_use_owner():return require_auth and current_role()=="owner"
    def atlas_namespace():return "production" if require_auth else "test"
    def hash_remote(value):
        if not value:return None
        salt=app.secret_key.encode("utf-8")
        return hashlib.sha256(salt+str(value).encode("utf-8")).hexdigest()
    def current_identity():
        if not require_auth:return {"user_id":"local-dev-user","username":"local_dev","display_name":"Local Developer","role":"developer","authenticated":False}
        if db_factory and not legacy_json_readonly:
            ident=db_identity()
            if ident:return ident
            return {"authenticated":False}
        user=legacy_session_user() or {}
        return {"user_id":user.get("user_id"),"username":user.get("username"),"display_name":user.get("display_name"),"role":normalize_role(user.get("role")),"authenticated":True}
    def require_owner_api():
        if not authenticated():return jsonify({"error":"authentication_required"}),401
        if not can_use_owner():return jsonify({"error":"forbidden"}),403
        return None
    def require_admin_api():
        if not authenticated():return jsonify({"error":"authentication_required"}),401
        if not can_use_admin():return jsonify({"error":"forbidden"}),403
        return None
    def safe_next(value,role):
        raw=str(value or "")
        parsed=urlsplit(raw)
        if not raw.startswith("/") or raw.startswith("//") or parsed.scheme or parsed.netloc or "\\" in raw or parsed.path.startswith("/api/"):return None
        return raw if page_allowed(role,parsed.path) else None
    def redact_debug(value):
        if can_view_debug():return value
        if isinstance(value,list):return [redact_debug(x) for x in value]
        if isinstance(value,dict):
            if "_raw" in value:return value
            return {k:redact_debug(v) for k,v in value.items() if k not in DEBUG_FIELDS}
        return value
    def csrf():
        if "csrf_token" not in session:session["csrf_token"]=secrets.token_urlsafe(32)
        return session["csrf_token"]
    def page_auth(fn):
        @wraps(fn)
        def wrapped(*a,**kw):
            if not authenticated():return redirect(url_for("login",next=request.path))
            return fn(*a,**kw)
        return wrapped
    def forbidden_page():
        ident=current_identity();role=normalize_role(ident.get("role"));home=landing_path(role)
        return Response(f'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>403 · C.O.D.E. Atlas</title><link rel="stylesheet" href="/style.css"></head><body class="login-page"><main class="login-card"><p class="eyebrow">HTTP 403</p><h1>你没有访问此页面的权限</h1><p>当前角色：{role}</p><div class="toolbar"><a class="button" href="{home}">返回自己的工作台</a><a class="button-sm" href="/discover">返回研究首页</a></div></main></body></html>''',403,mimetype="text/html")
    @app.after_request
    def security_headers(response):
        response.headers["X-Content-Type-Options"]="nosniff";response.headers["X-Frame-Options"]="DENY";response.headers["Referrer-Policy"]="no-referrer";response.headers["Content-Security-Policy"]="default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; base-uri 'self'; frame-ancestors 'none'";response.headers["Permissions-Policy"]="clipboard-write=(self)"
        if authenticated():response.headers["Cache-Control"]="no-store"
        return response
    @app.route("/healthz")
    def healthz():return jsonify({"status":"ok"})
    @app.route("/login",methods=["GET","POST"])
    def login():
        if not require_auth:return redirect("/")
        error="";token=csrf()
        if request.method=="POST":
            username=request.form.get("username","").strip();remote=request.remote_addr or "unknown"
            if request.form.get("csrf_token")!=token:return Response("CSRF validation failed",403)
            normalized=username.casefold()
            if limiter.locked(remote,normalized):LOG.warning("atlas_auth_locked remote_addr=%s",remote);error=LOGIN_ERROR
            else:
                if db_factory and not legacy_json_readonly:
                    try:
                        with session_scope(db_factory) as dbs:
                            user=authenticate_user(dbs,username=normalized,password=request.form.get("password",""),request_context={"ip_hash":hash_remote(remote),"session_hash":hash_remote(token),"request_id":request.headers.get("X-Request-ID")})
                            user_id=user.user_id
                        limiter.success(remote,normalized);session.clear();session["atlas_user_id"]=user_id;session["atlas_session_version"]=user.session_version;session["csrf_token"]=secrets.token_urlsafe(32);LOG.info("atlas_db_auth_success username=%s",normalized);destination=safe_next(request.args.get("next"),user.role) or landing_path(user.role,must_change_password=user.must_change_password);return redirect(destination)
                    except (AuthError,ValueError):
                        limiter.fail(remote,normalized);LOG.warning("atlas_db_auth_failed username=%s remote_addr=%s",normalized or "<empty>",remote);error=LOGIN_ERROR
                else:
                    user=users.get(normalized);valid=bool(user and user.get("enabled",True) and check_password_hash(user["password_hash"],request.form.get("password","")))
                    if valid:
                        role=normalize_role(user.get("role"));limiter.success(remote,normalized);session.clear();session["atlas_user"]={"user_id":None,"username":normalized,"display_name":user.get("display_name",normalized),"role":role};session["csrf_token"]=secrets.token_urlsafe(32);user["last_login_at"]=utc_now_iso();user["failed_login_count"]=0;users_file_path and write_user_store(users_file_path,users,invites);LOG.info("atlas_auth_success username=%s",normalized);destination=safe_next(request.args.get("next"),role) or landing_path(role);return redirect(destination)
                limiter.fail(remote,normalized);LOG.warning("atlas_auth_failed username=%s remote_addr=%s",normalized or "<empty>",remote);error=LOGIN_ERROR
        return LOGIN_HTML.format(error=f'<p class="error">{error}</p>' if error else "",csrf=token,warning=f'<p class="badge warn">{WARNING_PUBLIC_PREVIEW_HTTP}</p>' if public_preview and request.scheme=="http" else "")
    @app.route("/logout")
    def logout():return redirect("/login" if require_auth else "/")
    @app.route("/api/logout",methods=["POST"])
    def api_logout():
        if not secrets.compare_digest(request.headers.get("X-CSRF-Token",""),csrf()):return jsonify({"error":"csrf_token_invalid"}),403
        session.clear();return jsonify({"ok":True})
    @app.route("/api/registration-config")
    def registration_config():return jsonify({"allow_registration":bool(require_auth and allow_registration)})
    @app.route("/register")
    def register_page():
        if not require_auth or not allow_registration:return redirect("/login")
        return REGISTER_HTML.format(csrf=csrf())
    @app.route("/api/register",methods=["POST"])
    def api_register():
        if not require_auth or not allow_registration:return jsonify({"error":PUBLIC_REGISTER_ERROR}),403
        if not secrets.compare_digest(request.headers.get("X-CSRF-Token",""),csrf()):return jsonify({"error":"csrf_token_invalid"}),403
        data=request.get_json(silent=True) or {};remote=request.remote_addr or "unknown";raw_username=data.get("username","")
        try:username=validate_username(raw_username)
        except ValueError:username=str(raw_username or "").strip().casefold()[:32] or "<invalid>"
        if register_limiter.locked(remote,username):LOG.warning("atlas_register_locked remote_addr=%s",remote);return jsonify({"error":PUBLIC_REGISTER_ERROR}),429
        try:
            username=validate_username(data.get("username"));display_name=validate_display_name(data.get("display_name"));password=validate_password_strength(data.get("password"))
            if password!=str(data.get("confirm_password") or ""):raise ValueError("password_mismatch")
            if db_factory and not legacy_json_readonly:
                with session_scope(db_factory) as dbs:
                    user=register_with_invite(dbs,username=username,display_name=display_name,password=password,confirm_password=data.get("confirm_password"),invite_code=data.get("invite_code",""),request_context={"ip_hash":hash_remote(remote),"session_hash":hash_remote(csrf()),"request_id":request.headers.get("X-Request-ID")})
                    role=user.role
                register_limiter.success(remote,username);LOG.info("atlas_db_register_success username=%s role=%s",username,role);return jsonify({"ok":True,"message":"注册成功，请登录"}),201
            else:
                if username in users:raise ValueError("duplicate_username")
                invite=find_usable_invite(invites,data.get("invite_code",""))
                if not invite:raise ValueError("invalid_invite")
                role=invite.get("role","reviewer") if invite.get("role") in CREATABLE_ROLES else "reviewer"
                users[username]={"username":username,"password_hash":hash_password(password),"display_name":display_name,"role":role,"enabled":True,"created_at":utc_now_iso(),"failed_login_count":0}
                invite["uses"]=int(invite.get("uses",0))+1;write_user_store(users_file_path,users,invites);register_limiter.success(remote,username);LOG.info("atlas_register_success username=%s role=%s invite_label=%s",username,role,invite.get("label",""));return jsonify({"ok":True,"message":"注册成功，请登录"}),201
        except Exception as error:
            register_limiter.fail(remote,username);LOG.warning("atlas_register_failed remote_addr=%s reason=%s",remote,type(error).__name__);return jsonify({"error":PUBLIC_REGISTER_ERROR}),400
    @app.route("/api/session")
    def api_session():
        if not authenticated():return jsonify({"error":"authentication_required"}),401
        user=current_identity() if require_auth else None;role=current_role();tasks=task_summary(user);allowed=allowed_workspaces_for_role(role,tasks)
        if user and user.get("must_change_password"):allowed=["discover"]
        capabilities=role_capabilities(role)
        if user and user.get("must_change_password"):capabilities={key:False for key in capabilities}|{"browse_research":True}
        navigation=navigation_for(role,tasks) if not (user and user.get("must_change_password")) else []
        public_user={"id":user.get("user_id"),"username":user.get("username"),"display_name":user.get("display_name"),"role":role} if user else None
        payload={"authenticated":bool(user and user.get("authenticated")) if require_auth else False,"user":public_user,"csrf_token":csrf(),"auth_required":require_auth,"landing_path":landing_path(role,must_change_password=bool(user and user.get("must_change_password"))),"capabilities":capabilities,"task_summary":tasks,"navigation":navigation,"navigation_capabilities":[item["id"] for item in navigation],"allowed_modes":allowed_modes_for_role(role),"allowed_workspaces":allowed,"debug_access":can_view_debug(),"registration_enabled":bool(require_auth and allow_registration),"database_enabled":bool(db_factory),"namespace":atlas_namespace(),"must_change_password":bool(user and user.get("must_change_password"))}
        if user:payload.update({"username":user.get("username"),"display_name":user.get("display_name"),"role":role})
        else:payload.update({"username":None,"display_name":None,"role":role})
        return jsonify(payload)
    @app.route("/api/<path:subpath>",methods=["GET","POST"])
    def api_route(subpath):
        if not authenticated():return jsonify({"error":"authentication_required"}),401
        path="/api/"+subpath
        if path=="/api/db/health":
            if not can_use_dev():return jsonify({"error":"forbidden"}),403
            if not db_engine:return jsonify({"error":"database_not_configured"}),503
            return jsonify(sqlite_health(db_engine))
        if path=="/api/console/overview":
            if not can_use_dev():return jsonify({"error":"forbidden"}),403
            failures=[]
            for failure in sorted((api.configured_root/"sync_audit").glob("failed_*.json"))[-20:]:
                try:
                    value=json.loads(failure.read_text(encoding="utf-8"));failures.append({"error_code":value.get("error_code"),"error_summary":value.get("error_summary"),"occurred_at":value.get("occurred_at")})
                except (OSError,ValueError):continue
            metadata=list(api.case_metadata.values())
            return jsonify({"handoff_sources":api.projection_manifest.get("source_manifests",[]),"projection":{"projection_id":api.projection_manifest.get("projection_id"),"schema_version":api.projection_manifest.get("schema_version"),"adapter_version":api.projection_manifest.get("adapter_version"),"counts":api.projection_manifest.get("counts",{}),"validation_status":api.projection_manifest.get("validation_status")},"database":sqlite_health(db_engine) if db_engine else {"status":"not_configured"},"capabilities":[{"case_id":row.get("case_id"),"capabilities":row.get("capabilities",{})} for row in metadata],"sync_failures":failures,"blind_review_payload_included":False})
        ident_for_gate=current_identity()
        if ident_for_gate.get("must_change_password") and path not in {"/api/session","/api/logout","/api/account","/api/account/change-password"} and not path.startswith("/api/password-reset/"):
            return jsonify({"error":"password_change_required"}),403
        if path=='/api/system-a-machine-results':
            if request.method!='GET':return jsonify(error='read_only_system_a_snapshot'),405
            if current_role() in ('reviewer','adjudicator'):return jsonify(error='blind_review_scope_excludes_machine_decisions'),403
            from .machine_results import read_results
            research_root=os.environ.get('SYSTEM_A_RESEARCH_ROOT',str(Path(__file__).resolve().parents[4]/'research_runs'))
            return jsonify(read_results(research_root))
        if path.startswith("/api/password-reset/"):
            token=path.removeprefix("/api/password-reset/")
            if request.method=="GET":return jsonify({"valid":True})
            body=request.get_json(silent=True) or {}
            with session_scope(db_factory) as dbs:return jsonify(complete_password_reset(dbs,token=token,new_password=body.get("password",""),confirm_password=body.get("confirm_password","")))
        if path=="/api/account":
            ident=current_identity()
            if not ident.get("authenticated"):return jsonify({"error":"authentication_required"}),401
            with session_scope(db_factory) as dbs:
                user=dbs.get(User,ident.get("user_id"))
                return jsonify({"user":serialize_user(dbs,user) if user else None})
        if path=="/api/account/change-password" and request.method=="POST":
            ident=current_identity()
            if not ident.get("authenticated"):return jsonify({"error":"authentication_required"}),401
            body=request.get_json(silent=True) or {}
            with session_scope(db_factory) as dbs:
                result=change_password(dbs,user_id=ident.get("user_id"),current_password=body.get("current_password",""),new_password=body.get("password",""),confirm_password=body.get("confirm_password",""),actor=ident)
            session["atlas_session_version"]=result["session_version"]
            return jsonify(result)
        if path.startswith("/api/guidelines/"):
            schema_id=path.removeprefix("/api/guidelines/")
            try:
                schema=get_schema(schema_id)
            except Exception:
                return jsonify({"error":"schema_not_found"}),404
            return jsonify({"schema_id":schema.schema_id,"instructions_version":schema.instructions_version,"instructions_hash":schema.instructions_hash,"updated_at":"2026-07-11","fields":schema.definition.get("fields",[]),"examples":["Static example: opposite signs alone are not sufficient for true_conflict.","Static example: time maps deterministically to duration for context evaluation."],"title":schema.definition.get("title","")})
        if request.method in {"POST","PUT","PATCH","DELETE"}:
            if not secrets.compare_digest(request.headers.get("X-CSRF-Token",""),csrf()):return jsonify({"error":"csrf_token_invalid"}),403
        if path.startswith("/api/admin/"):
            denied=require_admin_api()
            if denied:return denied
            body=request.get_json(silent=True) or {};ident=current_identity()
            try:
                with session_scope(db_factory) as dbs:
                    if path=="/api/admin/overview":
                        value=admin_overview(dbs)
                        value["sampling_frame_status"]=api.sampling_frames()["current"]["status"]
                        return jsonify(value)
                    if path=="/api/admin/users":
                        return jsonify(admin_users(dbs,q=request.args.get("q"),role=request.args.get("role"),enabled=request.args.get("enabled"),onboarding=request.args.get("onboarding"),has_tasks=request.args.get("has_tasks"),project_id=request.args.get("project_id"),never_logged_in=request.args.get("never_logged_in"),recent_days=int(request.args.get("recent_days") or 0) or None,sort_by=request.args.get("sort_by"),sort_direction=request.args.get("sort_direction"))) if request.method=="GET" else (jsonify(admin_create_user(dbs,admin=ident,username=body.get("username"),display_name=body.get("display_name"),role=body.get("role"))),201)
                    if path=="/api/admin/users/bulk" and request.method=="POST":return jsonify(admin_bulk_update_users(dbs,admin=ident,user_ids=body.get("user_ids") or [],action=body.get("action") or ""))
                    if path.startswith("/api/admin/users/") and path.endswith("/workload") and request.method=="GET":
                        user_id=path.removeprefix("/api/admin/users/").removesuffix("/workload").strip("/")
                        return jsonify(admin_user_workload(dbs,user_id=user_id))
                    if path.startswith("/api/admin/user/"):
                        tail=path.removeprefix("/api/admin/user/").strip("/");parts=tail.split("/");user_id=parts[0];action=parts[1] if len(parts)>1 else ""
                        if len(parts)==1 and request.method=="GET":return jsonify(admin_user_workload(dbs,user_id=user_id))
                        if action=="enable" and request.method=="POST":return jsonify(admin_update_user(dbs,admin=ident,user_id=user_id,enabled=True))
                        if action=="disable" and request.method=="POST":return jsonify(admin_update_user(dbs,admin=ident,user_id=user_id,enabled=False))
                        if action=="change-role" and request.method=="POST":return jsonify(admin_change_role(dbs,admin=ident,user_id=user_id,role=body.get("role")))
                        if action=="revoke-sessions" and request.method=="POST":return jsonify(admin_revoke_sessions(dbs,admin=ident,user_id=user_id))
                        if action=="issue-password-reset" and request.method=="POST":return jsonify(admin_issue_reset_link(dbs,admin=ident,user_id=user_id,base_url=request.host_url.rstrip("/")))
                    if path=="/api/admin/invites":return jsonify(admin_invites(dbs)) if request.method=="GET" else (jsonify(admin_create_invite(dbs,admin=ident,label=body.get("label"),role=body.get("role") or "researcher",max_uses=int(body.get("max_uses") or 1),project_scope=body.get("project_scope") or {},notes=body.get("notes") or "",base_url=request.host_url.rstrip("/"))),201)
                    if path.startswith("/api/admin/invite/"):
                        tail=path.removeprefix("/api/admin/invite/").strip("/");parts=tail.split("/");invite_id=parts[0];action=parts[1] if len(parts)>1 else ""
                        if action in {"enable","disable"} and request.method=="POST":return jsonify(admin_set_invite_enabled(dbs,admin=ident,invite_id=invite_id,enabled=action=="enable"))
                    if path=="/api/admin/projects":return jsonify(admin_projects(dbs))
                    if path=="/api/admin/assignment-capabilities":return jsonify(assignment_capability())
                    if path=="/api/admin/review-items":
                        project=dbs.get(EvaluationProject,request.args.get("project_id"))
                        if not project or project.namespace!="pilot":return jsonify({"error":"project_not_found"}),404
                        rows=dbs.execute(select(ReviewItem).where(ReviewItem.namespace==project.namespace).order_by(ReviewItem.case_id,ReviewItem.review_item_id)).scalars().all()
                        return jsonify({"items":[{"review_item_id":row.review_item_id,"case_id":row.case_id,"item_type":row.item_type,"source_scope":row.source_scope or "unknown"} for row in rows],"total":len(rows)})
                    if path=="/api/admin/batches" and request.method=="GET":return jsonify(operations_batches(dbs,pilot_only=True))
                    if path in {"/api/admin/batches/preview","/api/admin/batches"} and request.method=="POST":
                        frame=api.sampling_frames()["current"]
                        expected=body.get("expected_frame_hash") or ""
                        if expected and expected!=frame.get("frame_hash"):return jsonify({"error":"sampling_frame_changed","blockers":[{"code":"sampling_frame_changed","message":"Sampling Frame 已变化，请重新预览。"}]}),409
                        kwargs=dict(project_id=body.get("project_id"),item_ids=body.get("item_ids") or [],primary_reviewer_user_id=body.get("primary_reviewer_user_id"),secondary_reviewer_user_id=body.get("secondary_reviewer_user_id"),adjudicator_user_id=body.get("adjudicator_user_id"),strategy=body.get("strategy") or "fixed_review_triad",sampling_batch_id=body.get("sampling_batch_id"),expected_frame_hash=expected)
                        if path.endswith("/preview"):return jsonify(assignment_batch_preview(dbs,actor_role="admin",**kwargs))
                        result=create_assignment_batch(dbs,actor=ident,batch_name=body.get("batch_name") or "Pilot 审核批次",source=body.get("source") or "existing_review_items",**kwargs)
                        return jsonify(result),201
                    if path in {"/api/admin/sampling/frames","/api/admin/sampling/preview","/api/admin/sampling/create"}:
                        status,value=api.dispatch(path,request.args.to_dict(flat=False),method=request.method,body=body)
                        return jsonify(value),status
                    if path=="/api/admin/quality":return jsonify(admin_quality(dbs))
                    if path=="/api/admin/pilot/preview" and request.method=="POST":return jsonify(admin_pilot_preview(dbs,case_ids=body.get("case_ids"),item_types=body.get("item_types"),source_scope=body.get("source_scope"),item_ids=body.get("item_ids"),primary_reviewer_user_id=body.get("primary_reviewer_user_id"),secondary_reviewer_user_id=body.get("secondary_reviewer_user_id"),adjudicator_user_id=body.get("adjudicator_user_id"),batch_size=int(body.get("batch_size") or 20),random_seed=body.get("random_seed")))
                    if path=="/api/admin/pilot/create" and request.method=="POST":
                        preview=admin_pilot_preview(dbs,case_ids=body.get("case_ids"),item_types=body.get("item_types"),source_scope=body.get("source_scope"),item_ids=body.get("item_ids"),primary_reviewer_user_id=body.get("primary_reviewer_user_id"),secondary_reviewer_user_id=body.get("secondary_reviewer_user_id"),adjudicator_user_id=body.get("adjudicator_user_id"),batch_size=int(body.get("batch_size") or 20),random_seed=body.get("random_seed"))
                        if preview.get("blocked"):return jsonify({"error":"pilot_preview_blocked","preview":preview}),422
                        result=create_project_with_assignments(dbs,owner=ident,name=body.get("name") or "Admin-created Pilot",namespace="pilot",annotation_schema_version=body.get("annotation_schema_version") or "atlas_annotation_v1",primary_reviewer_user_id=body.get("primary_reviewer_user_id"),secondary_reviewer_user_id=body.get("secondary_reviewer_user_id"),adjudicator_user_id=body.get("adjudicator_user_id"),batch_size=int(body.get("batch_size") or 20),case_ids=body.get("case_ids"),item_ids=preview.get("selected_review_item_ids"))
                        return jsonify({"project":result,"preview":preview}),201
            except AssignmentStrategyNotSupported as error:return jsonify({"error":error.code,"blockers":error.blockers,"assignment_capability":assignment_capability()}),422
            except PermissionError as error:return jsonify({"error":str(error)}),403
            except KeyError:return jsonify({"error":"not_found"}),404
            except (ValueError,TypeError) as error:return jsonify({"error":str(error)}),400
            return jsonify({"error":"not_found"}),404
        if path.startswith("/api/owner/"):
            denied=require_owner_api()
            if denied:return denied
            body=request.get_json(silent=True) or {}
            ident=current_identity()
            try:
                with session_scope(db_factory) as dbs:
                    if path=="/api/owner/pilot-reviews/export" and request.method=="GET":
                        project_id=request.args.get('project_id');project=dbs.get(EvaluationProject,project_id) if project_id else None
                        if not project or project.namespace not in ('pilot','test'):return jsonify({'error':'pilot_project_required'}),400
                        try:limit=min(500,max(1,int(request.args.get('limit','100'))));offset=max(0,int(request.args.get('offset','0')))
                        except ValueError:return jsonify({'error':'invalid_page'}),400
                        rows=dbs.execute(select(Annotation,ReviewItem).join(ReviewItem,Annotation.review_item_id==ReviewItem.review_item_id).where(Annotation.project_id==project_id,ReviewItem.item_type.in_(['ai_provisional_case_review','ai_provisional_pair_review','ai_provisional_case_attempt','ai_provisional_experimental_package'])).order_by(Annotation.annotation_id).limit(limit+1).offset(offset)).all()
                        values=[]
                        for annotation,item in rows[:limit]:
                            value=annotation_to_dict(annotation);value['case_id']=item.case_id;value['review_item_source_hash']=item.source_hash;value['scientific_authorization']=False;value['human_gold']=False;values.append(value)
                        from code_engine.discovery.ai_review_shadow import content_hash
                        from code_engine.system_b.persistence.services.audit_service import write_audit_event
                        export={'schema_version':'AtlasPilotReviewExportV1','project_id':project_id,'offset':offset,'has_more':len(rows)>limit,'items':values,'exported_by_user_id':ident.get('user_id'),'scientific_authorization':False,'human_gold':False}
                        export['page_sha256']=content_hash(export)
                        write_audit_event(dbs,action='pilot_review_export',object_type='evaluation_project',object_id=project_id,actor=ident,project_id=project_id,metadata={'offset':offset,'count':len(values),'page_sha256':export['page_sha256']})
                        return jsonify(export),200
                    if path in {"/api/owner/claim-evaluation/readiness","/api/owner/claim-evaluation/pilot-samples","/api/owner/sampling/frames","/api/owner/sampling/preview","/api/owner/sampling/create"}:
                        status,value=api.dispatch(path,request.args.to_dict(flat=False),method=request.method,body=body)
                        return jsonify(value),status
                    if path=="/api/owner/overview":
                        value=owner_overview(dbs);value["operations"]=admin_overview(dbs);value["sampling_frame_status"]=api.sampling_frames()["current"]["status"]
                        return jsonify(value)
                    if path=="/api/owner/operations/users":
                        value=admin_users(dbs,q=request.args.get("q"),role=request.args.get("role"),enabled=request.args.get("enabled"),onboarding=request.args.get("onboarding"),has_tasks=request.args.get("has_tasks"),project_id=request.args.get("project_id"),never_logged_in=request.args.get("never_logged_in"),recent_days=int(request.args.get("recent_days") or 0) or None,sort_by=request.args.get("sort_by"),sort_direction=request.args.get("sort_direction"))
                        for row in value["items"]:row["admin_mutable"]=row["role"]!="owner"
                        return jsonify(value)
                    if path.startswith("/api/owner/operations/users/") and path.endswith("/workload") and request.method=="GET":
                        user_id=path.removeprefix("/api/owner/operations/users/").removesuffix("/workload").strip("/")
                        return jsonify(admin_user_workload(dbs,user_id=user_id))
                    if path=="/api/owner/operations/users/bulk" and request.method=="POST":return jsonify(admin_bulk_update_users(dbs,admin=ident,user_ids=body.get("user_ids") or [],action=body.get("action") or ""))
                    if path=="/api/owner/users":return jsonify(owner_users(dbs,q=request.args.get("q"),role=request.args.get("role"),enabled=request.args.get("enabled"))) if request.method=="GET" else (jsonify(owner_create_user(dbs,owner=ident,username=body.get("username"),display_name=body.get("display_name"),role=body.get("role"),temporary_password=True)),201)
                    if path.startswith("/api/owner/user/"):
                        tail=path.removeprefix("/api/owner/user/").strip("/")
                        parts=tail.split("/")
                        user_id=parts[0]
                        if len(parts)==1 and request.method=="GET":
                            user=dbs.get(User,user_id);return (jsonify({"user":serialize_user(dbs,user)}) if user else (jsonify({"error":"user_not_found"}),404))
                        action=parts[1] if len(parts)>1 else ""
                        if action=="enable" and request.method=="POST":return jsonify(owner_update_user(dbs,owner=ident,user_id=user_id,enabled=True))
                        if action=="disable" and request.method=="POST":return jsonify(owner_update_user(dbs,owner=ident,user_id=user_id,enabled=False))
                        if action=="change-role" and request.method=="POST":return jsonify(owner_change_role(dbs,owner=ident,user_id=user_id,role=body.get("role")))
                        if action=="revoke-sessions" and request.method=="POST":return jsonify(owner_revoke_sessions(dbs,owner=ident,user_id=user_id))
                        if action=="issue-temporary-password" and request.method=="POST":return jsonify(owner_issue_temporary_password(dbs,owner=ident,user_id=user_id))
                        if action=="issue-password-reset" and request.method=="POST":return jsonify(owner_issue_reset_link(dbs,owner=ident,user_id=user_id,base_url=request.host_url.rstrip("/")))
                        if len(parts)==1 and request.method=="PATCH":return jsonify(owner_update_user(dbs,owner=ident,user_id=user_id,display_name=body.get("display_name")))
                    if path=="/api/owner/invites":return jsonify(owner_invites(dbs)) if request.method=="GET" else (jsonify(owner_create_invite(dbs,owner=ident,label=body.get("label"),role=body.get("role") or body.get("default_role") or "reviewer",max_uses=int(body.get("max_uses") or 1),project_scope=body.get("project_scope") or {},notes=body.get("notes") or "",base_url=request.host_url.rstrip("/"))),201)
                    if path.startswith("/api/owner/invite/"):
                        tail=path.removeprefix("/api/owner/invite/").strip("/")
                        parts=tail.split("/")
                        invite_id=parts[0];action=parts[1] if len(parts)>1 else ""
                        if action=="disable" and request.method=="POST":return jsonify(owner_set_invite_enabled(dbs,owner=ident,invite_id=invite_id,enabled=False))
                        if action=="enable" and request.method=="POST":return jsonify(owner_set_invite_enabled(dbs,owner=ident,invite_id=invite_id,enabled=True))
                        if action=="usage":return jsonify(owner_invite_usage(dbs,invite_id=invite_id))
                    if path=="/api/owner/projects/correct-pilot-namespace" and request.method=="POST":return jsonify(correct_empty_pilot_project_namespace(dbs,owner=ident,project_id=body.get("project_id")))
                    if path=="/api/owner/projects":return jsonify(owner_projects(dbs))
                    if path=="/api/owner/operations/assignment-capabilities":return jsonify(assignment_capability())
                    if path=="/api/owner/operations/review-items":
                        project=dbs.get(EvaluationProject,request.args.get("project_id"))
                        if not project:return jsonify({"error":"project_not_found"}),404
                        rows=dbs.execute(select(ReviewItem).where(ReviewItem.namespace==project.namespace).order_by(ReviewItem.case_id,ReviewItem.review_item_id)).scalars().all()
                        return jsonify({"items":[{"review_item_id":row.review_item_id,"case_id":row.case_id,"item_type":row.item_type,"source_scope":row.source_scope or "unknown"} for row in rows],"total":len(rows)})
                    if path=="/api/owner/operations/batches" and request.method=="GET":return jsonify(operations_batches(dbs,pilot_only=False))
                    if path in {"/api/owner/operations/batches/preview","/api/owner/operations/batches"} and request.method=="POST":
                        frame=api.sampling_frames()["current"];expected=body.get("expected_frame_hash") or ""
                        if expected and expected!=frame.get("frame_hash"):return jsonify({"error":"sampling_frame_changed","blockers":[{"code":"sampling_frame_changed","message":"Sampling Frame 已变化，请重新预览。"}]}),409
                        kwargs=dict(project_id=body.get("project_id"),item_ids=body.get("item_ids") or [],primary_reviewer_user_id=body.get("primary_reviewer_user_id"),secondary_reviewer_user_id=body.get("secondary_reviewer_user_id"),adjudicator_user_id=body.get("adjudicator_user_id"),strategy=body.get("strategy") or "fixed_review_triad",sampling_batch_id=body.get("sampling_batch_id"),expected_frame_hash=expected)
                        if path.endswith("/preview"):return jsonify(assignment_batch_preview(dbs,actor_role="owner",**kwargs))
                        result=create_assignment_batch(dbs,actor=ident,batch_name=body.get("batch_name") or "审核批次",source=body.get("source") or "existing_review_items",**kwargs)
                        return jsonify(result),201
                    if path=="/api/owner/adjudication/status":return jsonify(owner_adjudication_status(dbs,project_id=request.args.get("project_id")))
                    if path=="/api/owner/system-state":return jsonify(owner_system_state(dbs,database_path=str(resolve_database_url(database_url or "sqlite:///data/code_atlas.db")).replace("sqlite:///",""),schema_head=sqlite_health(db_engine).get("schema_version") if db_engine else None))
                    if path=="/api/owner/pilot/preview" and request.method=="POST":
                        return jsonify(owner_pilot_preview(dbs,namespace=body.get("namespace") or "pilot",case_ids=body.get("case_ids"),item_types=body.get("item_types"),source_scope=body.get("source_scope"),item_ids=body.get("item_ids"),primary_reviewer_user_id=body.get("primary_reviewer_user_id"),secondary_reviewer_user_id=body.get("secondary_reviewer_user_id"),adjudicator_user_id=body.get("adjudicator_user_id"),batch_size=int(body.get("batch_size") or 20),random_seed=body.get("random_seed")))
                    if path=="/api/owner/pilot/create" and request.method=="POST":
                        preview=owner_pilot_preview(dbs,namespace=body.get("namespace") or "pilot",case_ids=body.get("case_ids"),item_types=body.get("item_types"),source_scope=body.get("source_scope"),item_ids=body.get("item_ids"),primary_reviewer_user_id=body.get("primary_reviewer_user_id"),secondary_reviewer_user_id=body.get("secondary_reviewer_user_id"),adjudicator_user_id=body.get("adjudicator_user_id"),batch_size=int(body.get("batch_size") or 20),random_seed=body.get("random_seed"))
                        if preview.get("blocked"):return jsonify({"error":"pilot_preview_blocked","preview":preview}),422
                        result=create_project_with_assignments(dbs,owner=ident,name=body.get("name") or "Owner-created Pilot",namespace="pilot",annotation_schema_version=body.get("annotation_schema_version") or body.get("guideline_version") or "atlas_annotation_v1",primary_reviewer_user_id=body.get("primary_reviewer_user_id"),secondary_reviewer_user_id=body.get("secondary_reviewer_user_id"),adjudicator_user_id=body.get("adjudicator_user_id"),batch_size=int(body.get("batch_size") or 20),case_ids=body.get("case_ids"),item_ids=preview.get("selected_review_item_ids"))
                        return jsonify({"project":result,"preview":preview}),201
                    if path=="/api/owner/people":return jsonify(owner_people(dbs))
                    if path=="/api/owner/quality":return jsonify(owner_quality_alerts(dbs))
                    if path=="/api/owner/audit":return jsonify(owner_audit_events(dbs,actor=request.args.get("actor"),action=request.args.get("action"),project_id=request.args.get("project_id"),limit=int(request.args.get("limit",200))))
                    if path=="/api/owner/assignments" and request.method=="POST":
                        return jsonify(create_project_with_assignments(dbs,owner=ident,name=body.get("name") or "Atlas Production Evaluation",namespace=body.get("namespace") or "production",annotation_schema_version=body.get("annotation_schema_version") or "atlas_annotation_v1",primary_reviewer_user_id=body.get("primary_reviewer_user_id"),secondary_reviewer_user_id=body.get("secondary_reviewer_user_id"),adjudicator_user_id=body.get("adjudicator_user_id"),batch_size=int(body.get("batch_size") or 50),case_ids=body.get("case_ids"),item_ids=body.get("item_ids"))),201
                    if path=="/api/owner/gold/readiness":return jsonify(gold_readiness(dbs,project_id=request.args.get("project_id") or body.get("project_id")))
                    if path=="/api/owner/gold/candidates":return jsonify({"items":gold_candidates(dbs,project_id=request.args.get("project_id") or body.get("project_id"))})
                    if path=="/api/owner/gold/freeze" and request.method=="POST":return jsonify(freeze_gold(dbs,owner=ident,project_id=body.get("project_id"),confirm=bool(body.get("confirm"))))
                    if path=="/api/owner/gold/supersede" and request.method=="POST":return jsonify(supersede_gold(dbs,owner=ident,project_id=body.get("project_id"),gold_version=int(body.get("gold_version"))))
                    if path=="/api/owner/evaluation/readiness":return jsonify(evaluation_readiness(dbs,project_id=request.args.get("project_id") or body.get("project_id"),gold_version=int(request.args.get("gold_version") or body.get("gold_version") or 0) or None))
                    if path=="/api/owner/evaluation/run" and request.method=="POST":return jsonify(run_evaluation(dbs,owner=ident,project_id=body.get("project_id"),gold_version=int(body.get("gold_version")),predictions=body.get("predictions") if isinstance(body.get("predictions"),dict) else None))
            except AssignmentStrategyNotSupported as error:return jsonify({"error":error.code,"blockers":error.blockers,"assignment_capability":assignment_capability()}),422
            except PermissionError as error:return jsonify({"error":str(error)}),403
            except KeyError as error:return jsonify({"error":str(error)}),404
            except (ValueError,TypeError) as error:return jsonify({"error":str(error)}),400
            return jsonify({"error":"not_found"}),404
        if db_factory and not legacy_json_readonly and path.startswith("/api/my/"):
            ident=current_identity()
            if not ident.get("authenticated"):return jsonify({"error":"authentication_required"}),401
            if not (can_use_review() or can_use_adjudication()):return jsonify({"error":"forbidden"}),403
            if path in {"/api/my/review-items","/api/my/onboarding","/api/my/onboarding/acknowledge"} and not can_use_review():return jsonify({"error":"forbidden"}),403
            body=request.get_json(silent=True) or {}
            with session_scope(db_factory) as dbs:
                if path=="/api/my/assignments":return jsonify({"items":my_assignments(dbs,user_id=ident.get("user_id"))})
                if path=="/api/my/batches":return jsonify({"items":my_batches(dbs,user_id=ident.get("user_id"))})
                if path=="/api/my/review-items":return jsonify({"items":redact_debug(my_review_items(dbs,user_id=ident.get("user_id"),summary=True,limit=min(100,max(1,int(request.args.get("limit","20")))),offset=max(0,int(request.args.get("offset","0")))))})
                if path=="/api/my/progress":return jsonify(my_progress(dbs,user_id=ident.get("user_id")))
                if path=="/api/my/onboarding":
                    rows=dbs.execute(select(Assignment,ReviewItem,EvaluationProject).join(ReviewItem,Assignment.review_item_id==ReviewItem.review_item_id).join(EvaluationProject,Assignment.project_id==EvaluationProject.project_id).where(Assignment.reviewer_user_id==ident.get("user_id"),Assignment.assignment_role.in_(["primary","secondary","expert"]))).all()
                    items=[];seen=set()
                    for assignment,item,project in rows:
                        schema=schema_for_item_type(item.item_type)
                        if not schema:continue
                        key=(project.project_id,schema.schema_id,schema.instructions_hash)
                        if key in seen:continue
                        seen.add(key)
                        ack=dbs.execute(select(UserOnboardingAcknowledgement).where(UserOnboardingAcknowledgement.user_id==ident.get("user_id"),UserOnboardingAcknowledgement.project_id==project.project_id,UserOnboardingAcknowledgement.schema_id==schema.schema_id,UserOnboardingAcknowledgement.instructions_hash==schema.instructions_hash)).scalar_one_or_none()
                        items.append({"project_id":project.project_id,"project_name":project.name,"namespace":project.namespace,"schema_id":schema.schema_id,"instructions_version":schema.instructions_version,"instructions_hash":schema.instructions_hash,"acknowledged":bool(ack),"acknowledged_at":ack.acknowledged_at.isoformat() if ack else ""})
                    return jsonify({"items":items,"required":any(not x["acknowledged"] and x["namespace"]=="pilot" for x in items)})
                if path=="/api/my/onboarding/acknowledge" and request.method=="POST":
                    schema=get_schema(body.get("schema_id") or "claim_review_v1")
                    existing=dbs.execute(select(UserOnboardingAcknowledgement).where(UserOnboardingAcknowledgement.user_id==ident.get("user_id"),UserOnboardingAcknowledgement.project_id==body.get("project_id"),UserOnboardingAcknowledgement.schema_id==schema.schema_id,UserOnboardingAcknowledgement.instructions_hash==schema.instructions_hash)).scalar_one_or_none()
                    if not existing:
                        dbs.add(UserOnboardingAcknowledgement(user_id=ident.get("user_id"),project_id=body.get("project_id"),schema_id=schema.schema_id,instructions_version=schema.instructions_version,instructions_hash=schema.instructions_hash))
                    return jsonify({"ok":True})
            return jsonify({"error":"not_found"}),404
        if db_factory and not legacy_json_readonly and path.startswith("/api/adjudication"):
            if path=="/api/adjudication/queue" and current_role()=="owner":
                with session_scope(db_factory) as dbs:
                    value=owner_adjudication_status(dbs,project_id=request.args.get("project_id"));value["items"]=[row for row in value["items"] if row.get("workflow_status")=="needs_adjudication"];value["total"]=len(value["items"]);return jsonify(value)
            if not can_use_adjudication():return jsonify({"error":"forbidden"}),403
            ident=current_identity()
            body=request.get_json(silent=True) or {}
            try:
                with session_scope(db_factory) as dbs:
                    if path=="/api/adjudication/summary":return jsonify(adjudication_summary(dbs,identity=ident))
                    if path=="/api/adjudication/queue":return jsonify({"items":adjudication_queue(dbs,identity=ident,project_id=request.args.get("project_id"))})
                    review_item_id=path.removeprefix("/api/adjudication/").strip("/")
                    project_id=request.args.get("project_id") or body.get("project_id")
                    if request.method=="GET":return jsonify(redact_debug(adjudication_detail(dbs,identity=ident,project_id=project_id,review_item_id=review_item_id)))
                    if request.method=="POST":return jsonify(submit_adjudication(dbs,identity=ident,project_id=project_id,review_item_id=review_item_id,payload=body,request_context={"request_id":request.headers.get("X-Request-ID"),"ip_hash":hash_remote(request.remote_addr),"session_hash":hash_remote(session.get("csrf_token"))}))
            except StaleAnnotationRevision as error:return jsonify({"error":str(error)}),409
            except PermissionError:return jsonify({"error":"not_found"}),404
            except (ValueError,KeyError,TypeError) as error:return jsonify({"error":str(error)}),400
        if path.startswith(("/api/review","/api/annotation","/api/annotations")) and not can_use_review():return jsonify({"error":"forbidden"}),403
        if path.startswith(("/api/entities","/api/entity/","/api/triples","/api/triple/","/api/chains","/api/chain/","/api/dossiers/audit","/api/dossier-audit","/api/claim-evaluation")) and not can_use_dev():return jsonify({"error":"forbidden"}),403
        if db_factory and not legacy_json_readonly:
            if require_auth and path == "/api/review-workspace" and request.method == "GET":
                ident = current_identity()
                with session_scope(db_factory) as dbs:
                    return jsonify(my_review_workspace(dbs, user_id=ident.get("user_id")))
            if require_auth and path == "/api/review-layers" and request.method == "GET":
                ident = current_identity()
                case_id = request.args.get("case_id") or ""
                with session_scope(db_factory) as dbs:
                    workspace = my_review_workspace(dbs, user_id=ident.get("user_id"))
                case = next((row for row in workspace["cases"] if row["case_id"] == case_id), None)
                return jsonify(case or {"case_id": case_id, "total": 0, "reviewed": 0, "unreviewed": 0, "layers": []})
            if require_auth and path=="/api/review-items" and request.method=="GET":
                ident=current_identity()
                with session_scope(db_factory) as dbs:
                    limit=min(100,max(1,int(request.args.get('limit','20'))));offset=max(0,int(request.args.get('offset','0')))
                    items=my_review_items(dbs,user_id=ident.get("user_id"),case_id=request.args.get("case_id"),item_type=request.args.get("item_type"),project_id=request.args.get("project_id"),limit=limit+1,offset=offset,summary=True)
                return jsonify({"items":redact_debug(items[:limit]),"total":len(items[:limit]),"has_more":len(items)>limit,"offset":offset,"limit":limit})
            if require_auth and path.startswith("/api/review-item/") and request.method=="GET":
                ident=current_identity()
                item_id=path.removeprefix("/api/review-item/")
                scientific_page_requested=item_id.endswith('/scientific-page')
                if scientific_page_requested:item_id=item_id.removesuffix('/scientific-page')
                with session_scope(db_factory) as dbs:
                    row=dbs.execute(select(Assignment,ReviewItem).join(ReviewItem,Assignment.review_item_id==ReviewItem.review_item_id).where(Assignment.reviewer_user_id==ident.get("user_id"),Assignment.assignment_role.in_(["primary","secondary","expert"]),Assignment.review_item_id==item_id)).first()
                    if not row:return jsonify({"error":"review_item_not_found"}),404
                    assignment,item=row
                    annotation=dbs.execute(select(Annotation).where(Annotation.project_id==assignment.project_id,Annotation.review_item_id==item.review_item_id,Annotation.reviewer_user_id==ident.get("user_id"))).scalar_one_or_none()
                    project=dbs.get(EvaluationProject,assignment.project_id)
                    value=review_item_to_dict(item,annotation,assignment=assignment,project=project)
                    if scientific_page_requested:
                        from code_engine.system_b.persistence.services.pilot_review_display import scientific_page
                        if item.item_type not in ('ai_provisional_case_attempt','ai_provisional_case_review'):return jsonify({'error':'not_case_evidence'}),400
                        try:return jsonify(scientific_page(value['review_package'],int(request.args.get('offset','0')),int(request.args.get('limit','1')))),200
                        except ValueError:return jsonify({'error':'invalid_evidence_page'}),400
                    if request.args.get('presentation')=='summary' and item.item_type in ('ai_provisional_case_attempt','ai_provisional_case_review'):
                        from code_engine.system_b.persistence.services.pilot_review_display import case_display
                        value['review_package']=case_display(value['review_package'])
                    return jsonify(redact_debug(value)),200
            if path.startswith("/api/annotation/") and request.method=="POST":
                item_id=path.removeprefix("/api/annotation/")
                try:
                    with session_scope(db_factory) as dbs:
                        value=save_annotation(dbs,review_item_id=item_id,payload=request.get_json(silent=True) or {},identity=current_identity(),namespace=atlas_namespace(),request_id=request.headers.get("X-Request-ID"),ip_hash=hash_remote(request.remote_addr),session_hash=hash_remote(session.sid if hasattr(session,"sid") else session.get("csrf_token")))
                    return jsonify(redact_debug(value)),200
                except StaleAnnotationRevision as error:return jsonify({"error":str(error)}),409
                except SchemaValidationError as error:return jsonify({"error":str(error),"field_errors":error.field_errors}),400
                except PermissionError as error:return jsonify({"error":str(error)}),403
                except KeyError:return jsonify({"error":"review_item_not_found"}),404
                except (ValueError,TypeError) as error:return jsonify({"error":str(error)}),400
            if require_auth and path=="/api/review-metrics":
                ident=current_identity()
                with session_scope(db_factory) as dbs:return jsonify(my_review_metrics(dbs,user_id=ident.get("user_id"))),200
            if require_auth and path in {"/api/review-metrics/recompute","/api/review-export.csv","/api/review-export.jsonl"}:
                return jsonify({"error":"legacy_review_artifact_access_disabled"}),403
            if path=="/api/review-metrics":
                with session_scope(db_factory) as dbs:return jsonify(db_metrics(dbs,namespace=atlas_namespace())),200
            if path=="/api/annotations":
                ident=current_identity()
                with session_scope(db_factory) as dbs:
                    rows=dbs.execute(select(Annotation).where(Annotation.reviewer_user_id==ident.get("user_id"),Annotation.namespace==atlas_namespace())).scalars().all()
                    return jsonify({"items":[annotation_to_dict(x) for x in rows],"total":len(rows)}),200
        try:status,value=api.dispatch(path,request.args.to_dict(flat=False),method=request.method,body=request.get_json(silent=True) or {})
        except (ValueError,TypeError) as error:return jsonify({"error":str(error)}),400
        if isinstance(value,dict) and "_raw" in value:return Response(value["_raw"],status,mimetype=value["_content_type"].split(";")[0],headers={"Content-Disposition":f'attachment; filename="{value["_filename"]}"'})
        return jsonify(redact_debug(value)),status
    @app.route("/app.js")
    @app.route("/admin_operations.js")
    @app.route("/style.css")
    @app.route("/design_tokens.css")
    def asset():return send_from_directory(static,request.path.lstrip("/"))
    @app.route("/",defaults={"path":""})
    @app.route("/<path:path>")
    @page_auth
    def page(path):
        if not path and require_auth:return redirect(landing_path(current_role(),must_change_password=bool(current_identity().get("must_change_password"))))
        return send_from_directory(static,"index.html")
    @app.before_request
    def workspace_rbac():
        if not require_auth:return None
        if not authenticated() or request.path.startswith("/api/") or request.path in {"/login","/logout","/register","/app.js","/admin_operations.js","/style.css","/design_tokens.css","/healthz"}:return None
        if request.path.startswith("/adjudication"):
            return None if can_use_adjudication() else forbidden_page()
        if not page_allowed(current_role(),request.path):return forbidden_page()
    from code_engine.system_b.explorer.research_review import register as register_research_review
    register_research_review(app, db_factory, current_identity, csrf)
    return app

def serve(display_kg_root,review_root=None,host="127.0.0.1",port=8765,on_ready=None,**options):
    if options.get("public_preview") and host in ("127.0.0.1","localhost","0.0.0.0"):
        import sys
        print(f"\n{WARNING_PUBLIC_PREVIEW_HTTP}\n",file=sys.stderr)
    app=create_app(display_kg_root,review_root,**options);on_ready and on_ready();app.run(host=host,port=port,debug=False,use_reloader=False)
