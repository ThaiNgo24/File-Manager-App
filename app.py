import os
import uuid
from flask import Flask, render_template, request, jsonify, send_from_directory
from flask_sqlalchemy import SQLAlchemy
from werkzeug.utils import secure_filename
from dotenv import load_dotenv

# Tải biến môi trường
load_dotenv()

app = Flask(__name__)

# --- CẤU HÌNH BẢO MẬT & HỆ THỐNG ---
app.config['UPLOAD_FOLDER'] = 'uploads'
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # Giới hạn 16MB
ALLOWED_EXTENSIONS = {'txt', 'pdf', 'png', 'jpg', 'jpeg', 'doc', 'docx', 'xls', 'xlsx'}

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

@app.after_request
def set_security_headers(response):
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'SAMEORIGIN'
    response.headers['X-XSS-Protection'] = '1; mode=block'
    return response

# --- CẤU HÌNH DATABASE ---
database_url = os.getenv("DATABASE_URL", "sqlite:///database.db")
app.config['SQLALCHEMY_DATABASE_URI'] = database_url
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)

class FileRecord(db.Model):
    __tablename__ = 'files'
    id = db.Column(db.String, primary_key=True)
    original_name = db.Column(db.String, nullable=False)
    custom_name = db.Column(db.String, nullable=False)
    doc_code = db.Column(db.String)
    file_path = db.Column(db.String, nullable=False)
    file_ext = db.Column(db.String)

with app.app_context():
    db.create_all()

# --- API ROUTES ---
@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/files', methods=['GET'])
def get_files():
    search_query = request.args.get('q', '').lower()
    sort_by = request.args.get('sort', 'newest')
    
    query = FileRecord.query

    if search_query:
        query = query.filter(
            db.or_(
                db.func.lower(FileRecord.custom_name).contains(search_query),
                db.func.lower(FileRecord.doc_code).contains(search_query)
            )
        )

    if sort_by == 'oldest':
        query = query.order_by(FileRecord.id.asc()) 
    elif sort_by == 'name_asc':
        query = query.order_by(FileRecord.custom_name.asc())
    elif sort_by == 'name_desc':
        query = query.order_by(FileRecord.custom_name.desc())
    else: 
        query = query.order_by(FileRecord.id.desc())

    files = query.all()
    
    result = [{
        "id": f.id, "original_name": f.original_name, "custom_name": f.custom_name,
        "doc_code": f.doc_code, "file_path": f.file_path, "file_ext": f.file_ext
    } for f in files]
        
    return jsonify(result)

@app.route('/api/upload', methods=['POST'])
def upload_files():
    doc_code = request.form.get('doc_code', 'Không có mã')
    if not doc_code.strip():
        doc_code = 'Không có mã'
        
    uploaded_files = request.files.getlist('files[]')
    
    for i, file in enumerate(uploaded_files):
        if file.filename == '': continue
        if not allowed_file(file.filename):
            continue
            
        original_name = secure_filename(file.filename)
        file_ext = os.path.splitext(original_name)[1].lower()
        
        custom_name = request.form.get(f'custom_name_{i}', original_name)
        if not custom_name.strip():
            custom_name = original_name

        file_id = str(uuid.uuid4())
        save_name = f"{file_id}{file_ext}"
        file_path = os.path.join(app.config['UPLOAD_FOLDER'], save_name)
        
        file.save(file_path)
        
        new_record = FileRecord(
            id=file_id, original_name=original_name, custom_name=custom_name,
            doc_code=doc_code, file_path=save_name, file_ext=file_ext
        )
        db.session.add(new_record)
        
    db.session.commit()
    return jsonify({"status": "success"})

@app.route('/api/update/<file_id>', methods=['POST'])
def update_file(file_id):
    if 'file' not in request.files: 
        return jsonify({"error": "Không tìm thấy dữ liệu file"}), 400
    
    new_file = request.files['file']
    if new_file.filename == '': 
        return jsonify({"error": "Dữ liệu file trống"}), 400
    if not allowed_file(new_file.filename):
        return jsonify({"error": "Định dạng file không được phép"}), 400

    record = FileRecord.query.get(file_id)
    if record:
        try:
            os.remove(os.path.join(app.config['UPLOAD_FOLDER'], record.file_path))
        except OSError:
            pass

        original_name = secure_filename(new_file.filename)
        file_ext = os.path.splitext(original_name)[1].lower()
        save_name = f"{file_id}{file_ext}"
        
        new_file.save(os.path.join(app.config['UPLOAD_FOLDER'], save_name))

        record.file_path = save_name
        record.file_ext = file_ext
        db.session.commit()
    
    return jsonify({"status": "updated"})

@app.route('/api/edit/<file_id>', methods=['POST'])
def edit_file_info(file_id):
    data = request.json
    new_name = data.get('custom_name', '').strip()
    new_code = data.get('doc_code', '').strip()
    
    if not new_name: 
        return jsonify({"error": "Tên file không được để trống"}), 400

    record = FileRecord.query.get(file_id)
    if record:
        record.custom_name = new_name
        record.doc_code = new_code
        db.session.commit()
    
    return jsonify({"status": "success"})

@app.route('/api/delete', methods=['POST'])
def delete_files():
    data = request.json
    file_ids = data.get('ids', [])
    
    for file_id in file_ids:
        record = FileRecord.query.get(file_id)
        if record:
            try:
                os.remove(os.path.join(app.config['UPLOAD_FOLDER'], record.file_path))
            except OSError:
                pass
            db.session.delete(record)
            
    db.session.commit()
    return jsonify({"status": "success"})

@app.route('/download/<file_id>')
def download_file(file_id):
    record = FileRecord.query.get(file_id)
    
    if record:
        download_name = record.custom_name
        if not download_name.lower().endswith(record.file_ext):
            download_name += record.file_ext
            
        return send_from_directory(
            app.config['UPLOAD_FOLDER'], 
            record.file_path, 
            as_attachment=True, 
            download_name=download_name
        )
    return jsonify({"error": "Không tìm thấy hồ sơ hệ thống"}), 404

if __name__ == '__main__':
    app.run(debug=True, port=5000)