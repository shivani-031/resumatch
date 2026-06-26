import os
import re
from flask import Flask, request, jsonify
from flask_cors import CORS
from dotenv import load_dotenv
import PyPDF2
from pymongo import MongoClient

# Load credentials from .env
load_dotenv()

app = Flask(__name__)
# Enable CORS properly for cross-origin local requests
CORS(app)

# Security: Limit file size to 5MB
app.config['MAX_CONTENT_LENGTH'] = 5 * 1024 * 1024

# Connect using environment variable
client = MongoClient(os.getenv("MONGO_URI"))
db = client["resumatch_db"]
candidates_collection = db["candidates"]
users_collection = db["users"]  # New collection for login/signup data

JOB_KEYWORDS = ["javascript", "python", "mongodb", "html", "css", "node", "react", "git", "agile"]

def extract_contact_info(text):
    email_pattern = r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}'
    phone_pattern = r'(?:\+?\d{1,3}[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}'
    
    email_match = re.search(email_pattern, text)
    phone_match = re.search(phone_pattern, text)
    
    return (email_match.group(0) if email_match else "Not Found",
            phone_match.group(0) if phone_match else "Not Found")

def calculate_match_score(text, keywords):
    if not text: return 0
    text_lower = text.lower()
    matched = sum(1 for word in keywords if word in text_lower)
    return round((matched / len(keywords)) * 100, 2)

# --- ADDED AUTHENTICATION ROUTES FOR LOGIN & SIGNUP ---

@app.route('/signup', methods=['POST'])
def signup():
    data = request.get_json() or {}
    username = data.get('username', '').strip()
    password = data.get('password', '').strip()

    if not username or not password:
        return jsonify({"error": "Missing username or password"}), 400

    # Check if recruiter profile already exists
    if users_collection.find_one({"username": username}):
        return jsonify({"error": "Username already exists"}), 400

    users_collection.insert_one({"username": username, "password": password})
    return jsonify({"success": True}), 201

@app.route('/login', methods=['POST'])
def login():
    data = request.get_json() or {}
    username = data.get('username', '').strip()
    password = data.get('password', '').strip()

    user = users_collection.find_one({"username": username, "password": password})
    if user:
        return jsonify({"success": True}), 200
    
    return jsonify({"error": "Invalid username or password"}), 401

# --- FIXED UPLOAD ROUTE (NO MORE MONGO OBJECTID CRASHES) ---

@app.route('/upload', methods=['POST'])
def upload_resume():
    if 'resume' not in request.files:
        return jsonify({"error": "No file part"}), 400
        
    file = request.files['resume']
    candidate_name = request.form.get('name', 'Unknown Candidate')
    
    if file and file.filename.endswith('.pdf'):
        try:
            pdf_reader = PyPDF2.PdfReader(file)
            extracted_text = "".join([page.extract_text() or "" for page in pdf_reader.pages])
            
            email, phone = extract_contact_info(extracted_text)
            match_score = calculate_match_score(extracted_text, JOB_KEYWORDS)
            
            candidate_profile = {
                "name": candidate_name,
                "email": email,
                "phone": phone,
                "filename": file.filename,
                "match_score": match_score,
                "status": "Shortlisted" if match_score >= 50 else "Reviewed"
            }
            
            # Insert data into MongoDB
            candidates_collection.insert_one(candidate_profile)
            
            # CRITICAL FIX: Delete the generated MongoDB '_id' element from our dictionary 
            # so Flask can convert it to clean JSON text safely without crashing.
            if "_id" in candidate_profile:
                del candidate_profile["_id"]
                
            return jsonify(candidate_profile), 200
            
        except Exception as e:
            return jsonify({"error": f"Failed to process text parameters: {str(e)}"}), 500
            
    return jsonify({"error": "Invalid file format."}), 400

@app.route('/candidates', methods=['GET'])
def get_candidates():
    all_candidates = list(candidates_collection.find({}, {"_id": 0})) 
    return jsonify(all_candidates), 200

if __name__ == '__main__':
    app.run(port=5000, debug=True)