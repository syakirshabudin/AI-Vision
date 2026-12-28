import os
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE_DIR)

if 'pythonw.exe' in sys.executable.lower() or sys.stdout is None or not hasattr(sys.stdout, 'fileno'):
    try:
        log_file = open(os.path.join(BASE_DIR, 'server_output.log'), 'a', encoding='utf-8', buffering=1)
        sys.stdout = log_file
        sys.stderr = log_file
    except Exception:
        pass
import threading
import datetime
from flask import Flask, render_template, request, jsonify, send_from_directory, session, redirect, url_for
import config
import data_service
import auth_service

app = Flask(__name__)
app.secret_key = os.getenv('SECRET_KEY') or os.urandom(32).hex()
app.config['JSON_SORT_KEYS'] = False
app.config['TEMPLATES_AUTO_RELOAD'] = True
app.jinja_env.auto_reload = True

@app.context_processor
def inject_global_defaults():
    return {
        'filters': {'plants': [], 'workcells': [], 'bays': [], 'machines': [], 'models': [], 'servers': []}
    }

@app.route('/')
@app.route('/home')
def home():
    """Renders the Home intelligence hub with 4 core blocks."""
    try:
        home_data = data_service.get_home_dashboard_data()
        filters_data = home_data.get('filters') or {'plants': [], 'workcells': [], 'bays': [], 'machines': [], 'models': [], 'servers': []}
        return render_template(
            'home.html',
            active_page='home',
            page_title='Home - YOLO Dashboard',
            hostname=config.HOSTNAME,
            filters=filters_data,
            b1=home_data['block1'],
            b2=home_data['block2'],
            b3=home_data['block3'],
            b4=home_data['block4']
        )
    except Exception as e:
        import traceback
        traceback.print_exc()
        return f"<h3>500 Error in home()</h3><pre>{traceback.format_exc()}</pre>", 500

@app.route('/api/home/data')
def api_home_data():
    """Returns the latest home dashboard data for period switching & async refresh."""
    try:
        return jsonify(data_service.get_home_dashboard_data())
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500

@app.route('/api/home/buyoff_records')
def api_home_buyoff_records():
    """Server-side search, filtering, sorting, and pagination across all matched AI vs. Operator XML boards."""
    try:
        return jsonify(data_service.query_buyoff_records(request.args))
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'status': 'error', 'error': str(e)}), 500

@app.route('/overview')
def overview():
    """Renders the combined INI Telemetry & Inspection Overview."""
    cache = data_service.get_ini_cache()
    return render_template(
        'overview.html',
        active_page='overview',
        page_title='Overview - YOLO Dashboard',
        hostname=config.HOSTNAME,
        summary_dir=config.INI_SUMMARY_DIR,
        stats=cache['stats'],
        filters=cache['filters'],
        charts=cache['charts']
    )

@app.route('/plan')
def plan():
    """Renders the Microsoft SQL Server Build Plan page with analytics charts."""
    cache = data_service.get_build_plan_cache()
    return render_template(
        'plan.html',
        active_page='plan',
        page_title='Build Plan - YOLO Dashboard',
        hostname=config.HOSTNAME,
        stats=cache['stats'],
        filters=cache['filters'],
        charts=cache.get('charts', {})
    )

@app.route('/training')
def training_page():
    """Renders the YOLO Training Metrics & Model Evaluation Analytics page."""
    cache = data_service.get_training_cache()
    return render_template(
        'training.html',
        active_page='training',
        page_title='Training Metrics - YOLO Dashboard',
        hostname=config.HOSTNAME,
        stats=cache['stats'],
        models=cache['models'],
        charts=cache.get('charts', {}),
        last_updated=cache.get('last_updated'),
        training_dir=config.TRAINING_METRICS_DIR
    )

@app.route('/completion')
def completion_page():
    """Renders the Model Training Completion & Machine AI Status page."""
    try:
        comp_data = data_service.get_completion_dashboard_data()
        return render_template(
            'completion.html',
            active_page='completion',
            page_title='Completion - YOLO Dashboard',
            hostname=config.HOSTNAME,
            comp_data=comp_data
        )
    except Exception as e:
        import traceback
        traceback.print_exc()
        return f"<h3>500 Error in completion_page()</h3><pre>{traceback.format_exc()}</pre>", 500

@app.route('/api/completion/data')
def api_completion_data():
    """Returns JSON data for the Completion page."""
    try:
        force = request.args.get('force', '1') != '0'
        return jsonify(data_service.get_completion_dashboard_data(force=force))
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/login')
def login_page():
    """Renders the corporate LDAP login portal."""
    if session.get('user'):
        return redirect(url_for('home'))
    return render_template('login.html', hostname=config.HOSTNAME)

# =============================================================================
# AUTHENTICATION REST API ENDPOINTS
# =============================================================================

@app.route('/api/login', methods=['POST'])
def api_login():
    """Authenticates against the corporate LDAP Active Directory server."""
    data = request.get_json(silent=True) or {}
    username = data.get('username', '').strip()
    password = data.get('password', '')

    success, message, user_info = auth_service.verify_ldap_credentials(username, password)
    if success and user_info:
        session['user'] = user_info
        session.permanent = True
        return jsonify({
            'success': True,
            'message': message,
            'user': user_info
        })
    else:
        return jsonify({
            'success': False,
            'message': message
        }), 401

@app.route('/api/user_info')
def api_user_info():
    """Returns the current user profile or unauthenticated status."""
    user = session.get('user')
    if user:
        return jsonify(user)
    return jsonify({
        'authenticated': False,
        'username': None,
        'display_name': None,
        'first_name': None
    })

@app.route('/api/logout', methods=['POST', 'GET'])
def api_logout():
    """Logs out the active user session."""
    session.pop('user', None)
    if request.method == 'GET':
        return redirect(url_for('login_page'))
    return jsonify({'success': True, 'message': 'Logged out successfully'})

# =============================================================================
# DATA REST API ENDPOINTS
# =============================================================================

@app.route('/api/overview/records')
def api_overview_records():
    """Returns all parsed records across the summary INI files."""
    cache = data_service.get_ini_cache()
    return jsonify({
        'status': 'ok',
        'count': len(cache['records']),
        'records': cache['records']
    })

@app.route('/api/overview/stats')
def api_overview_stats():
    """Returns aggregated KPI metrics."""
    cache = data_service.get_ini_cache()
    return jsonify({
        'status': 'ok',
        'stats': cache['stats']
    })

@app.route('/api/overview/refresh', methods=['POST'])
def api_overview_refresh():
    """Triggers synchronous re-parsing of summary INI files."""
    success = data_service.parse_ini_files()
    cache = data_service.get_ini_cache()
    return jsonify({
        'status': 'ok' if success else 'error',
        'last_updated': cache['last_updated'],
        'count': cache['stats']['total_inspections'],
        'error': cache.get('error')
    })

@app.route('/api/plan/records')
def api_plan_records():
    """Returns live manufacturing build orders from SQL Server."""
    cache = data_service.get_build_plan_cache()
    return jsonify({
        'status': 'ok' if not cache.get('error') else 'error',
        'count': len(cache['records']),
        'records': cache['records'],
        'charts': cache.get('charts', {}),
        'message': cache.get('error')
    })

@app.route('/api/plan/refresh', methods=['POST'])
def api_plan_refresh():
    """Triggers synchronous re-query of SQL Server build plan."""
    success = data_service.fetch_build_plan_data()
    cache = data_service.get_build_plan_cache()
    return jsonify({
        'status': 'ok' if success else 'error',
        'last_updated': cache['last_updated'],
        'count': cache['stats']['total_orders'],
        'error': cache.get('error')
    })

@app.route('/api/refresh_db', methods=['GET', 'POST'])
def api_refresh_db():
    """Synchronously refreshes INI telemetry, Operator XML Buy-Off, SQL Build Plan, Readiness CSVs, and YOLO Training Metrics caches."""
    try:
        data_service.get_central_readiness_inventory(force=True)
        data_service.parse_ini_files()
        data_service.get_operator_xml_cache(force=True)
        data_service.fetch_build_plan_data()
        data_service.parse_training_metrics(force=True)
        data_service.invalidate_live_bay_cache()
        data_service.invalidate_aop_completion_cache()
        return jsonify({'status': 'success', 'message': 'Application data refreshed successfully!'})
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/logo/<path:filename>')
def serve_logo(filename):
    """Directly serves images from user's logo folder."""
    return send_from_directory(config.LOGO_DIR, filename)

@app.route('/api/training/data')
def api_training_data():
    """Returns all model training summaries and global KPIs."""
    cache = data_service.get_training_cache()
    return jsonify({
        'status': 'ok' if not cache.get('error') else 'error',
        'count': len(cache['models']),
        'stats': cache['stats'],
        'models': cache['models'],
        'charts': cache.get('charts', {}),
        'last_updated': cache.get('last_updated'),
        'error': cache.get('error')
    })

@app.route('/api/training/model/<path:model_name>')
def api_training_model_detail(model_name):
    """Returns epoch progression curve and hyperparameters for a specific model."""
    detail = data_service.get_model_training_detail(model_name)
    if detail:
        return jsonify({'status': 'ok', 'model': detail})
    return jsonify({
        'status': 'not_trained',
        'model_name': model_name,
        'message': f'Model {model_name} is pending offline training. No results.csv found in Training Metrics directory.'
    }), 200

@app.route('/api/training/refresh', methods=['POST'])
def api_training_refresh():
    """Triggers synchronous re-parsing of training metrics."""
    success = data_service.parse_training_metrics(force=True)
    cache = data_service.get_training_cache()
    return jsonify({
        'status': 'ok' if success else 'error',
        'last_updated': cache['last_updated'],
        'count': len(cache['models']),
        'error': cache.get('error')
    })

@app.route('/training/artifact/<path:model_name>/<filename>')
def serve_training_artifact(model_name, filename):
    """Serves generated visual artifacts like results.png or confusion_matrix.png."""
    safe_model = os.path.basename(model_name)
    safe_file = os.path.basename(filename)
    model_dir = os.path.join(config.TRAINING_METRICS_DIR, safe_model)
    return send_from_directory(model_dir, safe_file)

@app.route('/training/download/<path:model_name>/<filename>')
def download_training_file(model_name, filename):
    """Directly downloads results.csv or args.yaml for viewing in Excel."""
    safe_model = os.path.basename(model_name)
    safe_file = os.path.basename(filename)
    model_dir = os.path.join(config.TRAINING_METRICS_DIR, safe_model)
    return send_from_directory(model_dir, safe_file, as_attachment=True)

@app.route('/api/open_folder', methods=['POST'])
def api_open_folder():
    """Opens directory in Windows Explorer if running on Windows."""
    data = request.get_json(silent=True) or {}
    path = data.get('path', '').strip()
    if not path:
        return jsonify({'success': False, 'message': 'Path is required'}), 400
    try:
        norm_path = os.path.normpath(path)
        target = norm_path
        if not os.path.exists(target):
            parent = os.path.dirname(target)
            if os.path.exists(parent):
                target = parent

        if os.path.exists(target):
            os.startfile(target)
            return jsonify({'success': True, 'message': f'Opened in File Explorer: {target}', 'path': target})
        else:
            return jsonify({'success': False, 'message': f'Path not directly reachable on host: {path}', 'path': path}), 404
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500


def initialize_data_preload():
    """Preloads Readiness CSVs, INI files, Operator XML Buy-Off, SQL plan, and Training Metrics cache on startup."""
    print(f"[*] Preloading Centralized Labelling Readiness from: {config.GOOD_TEMPLATE_LEARNING_DIR}")
    data_service.get_central_readiness_inventory()
    print(f"[*] Preloading INI telemetry from: {config.INI_SUMMARY_DIR}")
    data_service.parse_ini_files()
    print(f"[*] Preloading Operator XML Buy-Off from: {config.AOI_XML_SUMMARY_DIR}")
    data_service.get_operator_xml_cache()
    print(f"[*] Preloading Build Plan orders from: {config.SQL_SERVER}\\{config.SQL_DATABASE}")
    data_service.fetch_build_plan_data()
    print(f"[*] Preloading YOLO Training Metrics from: {config.TRAINING_METRICS_DIR}")
    data_service.parse_training_metrics()
    print(f"[+] Data preload completed successfully!")
    print(f"[+] YOLO Dashboard ready at: http://{config.HOSTNAME}:{config.PORT}")


if __name__ == '__main__':
    try:
        initialize_data_preload()

        print("=================================================================")
        print(f"  YOLO DASHBOARD STARTED")
        print(f"  Local URL:        http://127.0.0.1:{config.PORT}")
        print(f"  Shared Link:      http://{config.HOSTNAME}:{config.PORT}")
        print("=================================================================")

        app.run(host=config.HOST, port=config.PORT, debug=False, threaded=True)
    except Exception as e:
        import traceback
        traceback.print_exc()
        try:
            if sys.stderr:
                sys.stderr.flush()
        except Exception:
            pass

