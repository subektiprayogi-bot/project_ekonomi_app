import os, json
from flask import Flask, render_template, request, redirect, url_for, flash
import pandas as pd
import plotly
import plotly.graph_objs as go

# Optional OpenAI: simulate if no key/module
try:
    import openai
    OPENAI_AVAILABLE = True
except Exception:
    openai = None
    OPENAI_AVAILABLE = False

BASE_DIR = os.path.dirname(__file__)
UPLOAD_FOLDER = os.path.join(BASE_DIR, 'uploads')
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

app = Flask(__name__)
app.secret_key = "ganti-dengan-rahasia"
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['MAX_CONTENT_LENGTH'] = 8 * 1024 * 1024

def find_col(df, keys):
    for k in keys:
        for c in df.columns:
            if k.lower() in str(c).lower():
                return c
    return None

def safe_parse_date(s):
    try:
        return pd.to_datetime(s)
    except Exception:
        return s

def build_plots(df):
    date_col = find_col(df, ['date','tahun','tanggal','year','period','time','month'])
    if date_col:
        try:
            df[date_col] = safe_parse_date(df[date_col])
            df = df.sort_values(by=date_col)
            x = df[date_col]
        except Exception:
            x = df.index
    else:
        x = df.index

    infl = find_col(df, ['inflasi','inflation'])
    suku = find_col(df, ['suku','bunga','interest'])
    cad = find_col(df, ['cadangan','devisa','reserve'])
    trx = find_col(df, ['transaksi','transaction','trans'])

    line_traces = []
    if infl: line_traces.append(go.Scatter(x=x, y=df[infl], mode='lines+markers', name=str(infl)))
    if suku: line_traces.append(go.Scatter(x=x, y=df[suku], mode='lines+markers', name=str(suku)))
    line_fig = {'data': line_traces, 'layout': {'title':'Tren Inflasi & Suku Bunga', 'xaxis':{'title':'Periode'}}}

    bar_traces = []
    if cad: bar_traces.append(go.Bar(x=x, y=df[cad], name=str(cad)))
    if trx: bar_traces.append(go.Bar(x=x, y=df[trx], name=str(trx)))
    bar_fig = {'data': bar_traces, 'layout': {'title':'Cadangan Devisa & Transaksi', 'barmode':'group', 'xaxis':{'title':'Periode'}}}

    return json.dumps(line_fig, cls=plotly.utils.PlotlyJSONEncoder), json.dumps(bar_fig, cls=plotly.utils.PlotlyJSONEncoder)

def ai_summarize(text, prompt=None):
    prompt = prompt or "Ringkas dan jelaskan isi laporan ini secara singkat untuk manajemen Bank Indonesia."
    api_key = os.environ.get('OPENAI_API_KEY')
    if not OPENAI_AVAILABLE or not api_key:
        # Simulasi sederhana
        s = ' '.join(text.strip().split('.')[:3]).strip()
        if not s: s = text[:300]
        return {"summary": "(SIMULASI) " + s, "insights": ["Periksa tren inflasi & suku bunga", "Analisis lebih lanjut direkomendasikan"]}
    try:
        openai.api_key = api_key
        resp = openai.ChatCompletion.create(
            model='gpt-3.5-turbo',
            messages=[
                {"role":"system","content":"Kamu adalah asisten yang merangkum laporan ekonomi untuk manajemen bank sentral."},
                {"role":"user","content": f"{prompt}\n\nLAPORAN:\n{text[:20000]}"}
            ],
            max_tokens=400,
            temperature=0.2
        )
        ai_text = resp.choices[0].message['content'].strip()
        sentences = [p.strip() for p in ai_text.split('.') if p.strip()]
        summary = '. '.join(sentences[:3]) + ('.' if sentences else '')
        insights = sentences[3:8] if len(sentences)>3 else [ai_text[:200]]
        return {"summary": summary, "insights": insights}
    except Exception as e:
        return {"summary": f"Error contacting OpenAI: {e}", "insights": []}

@app.route('/', methods=['GET','POST'])
def index():
    preview_html = None
    if request.method == 'POST':
        if 'file' not in request.files:
            flash("Tidak ada file terlampir.")
            return redirect(url_for('index'))
        f = request.files['file']
        if f.filename == '':
            flash("Pilih file terlebih dahulu.")
            return redirect(url_for('index'))
        fname = f.filename.replace(' ','_')
        save_path = os.path.join(app.config['UPLOAD_FOLDER'], fname)
        f.save(save_path)
        # store meta
        meta = {'filename': fname}
        with open(os.path.join(app.config['UPLOAD_FOLDER'],'last_upload.json'), 'w', encoding='utf-8') as mf:
            json.dump(meta, mf)
        # show preview for CSV
        if fname.lower().endswith('.csv'):
            try:
                df = pd.read_csv(save_path)
                preview_html = df.head(10).to_html(classes="table table-sm table-striped", index=False)
            except Exception as e:
                flash(f"Error membaca CSV: {e}")
        return render_template('index.html', preview=preview_html)
    return render_template('index.html', preview=preview_html)

@app.route('/dashboard')
def dashboard():
    meta_path = os.path.join(app.config['UPLOAD_FOLDER'],'last_upload.json')
    if not os.path.exists(meta_path):
        flash("Belum ada file diupload. Silakan kembali ke Home.")
        return redirect(url_for('index'))
    with open(meta_path,'r',encoding='utf-8') as mf:
        meta = json.load(mf)
    filename = meta.get('filename')
    full = os.path.join(app.config['UPLOAD_FOLDER'], filename)
    csv_file = None
    txt_file = None
    line_fig = None
    bar_fig = None
    ai_summary = None
    ai_insights = []
    try:
        if filename.lower().endswith('.csv'):
            df = pd.read_csv(full)
            line_fig, bar_fig = build_plots(df)
            csv_file = filename
        elif filename.lower().endswith('.txt'):
            with open(full, 'r', encoding='utf-8', errors='ignore') as fh:
                text = fh.read()
            res = ai_summarize(text)
            ai_summary = res.get('summary')
            ai_insights = res.get('insights')
            txt_file = filename
        else:
            flash("File tidak dikenali.")
    except Exception as e:
        flash(f"Error proses file: {e}")
    return render_template('dashboard.html', csv_file=csv_file, txt_file=txt_file,
                           line_fig=line_fig, bar_fig=bar_fig, ai_summary=ai_summary, ai_insights=ai_insights)

if __name__ == '__main__':
    debug = os.environ.get('FLASK_DEBUG','0') == '1'
    app.run(host='0.0.0.0', port=5000, debug=debug)
