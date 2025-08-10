from flask import Flask, request, jsonify, render_template
import psycopg2
from psycopg2.extras import RealDictCursor
import os
from datetime import datetime
import logging
import re

app = Flask(__name__)

# Database configuration
DATABASE_CONFIG = {
    'host': os.getenv('DB_HOST', 'localhost'),
    'database': os.getenv('DB_NAME', 'text_reply_db'),
    'user': os.getenv('DB_USER', 'postgres'),
    'password': os.getenv('DB_PASSWORD', '0000'),
    'port': os.getenv('DB_PORT', '5432')
}

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def get_db_connection():
    """Create and return a database connection"""
    try:
        conn = psycopg2.connect(**DATABASE_CONFIG)
        return conn
    except psycopg2.Error as e:
        logger.error(f"Database connection error: {e}")
        return None

def init_database():
    """Initialize the database with required tables"""
    conn = get_db_connection()
    if not conn:
        return False
    
    try:
        cursor = conn.cursor()
        
        # Create conversations table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS conversations (
                id SERIAL PRIMARY KEY,
                user_input TEXT NOT NULL,
                system_reply TEXT NOT NULL,
                timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                user_id VARCHAR(100) DEFAULT 'anonymous'
            )
        ''')
        
        # Create predefined responses table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS predefined_responses (
                id SERIAL PRIMARY KEY,
                pattern TEXT NOT NULL,
                response TEXT NOT NULL,
                priority INTEGER DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        # Insert default responses if table is empty
        cursor.execute('SELECT COUNT(*) FROM predefined_responses')
        count = cursor.fetchone()[0]
        
        if count == 0:
            default_responses = [
                ('hello', 'Hello! How can I help you?', 1),
                ('hi', 'Hi there! How can I assist you today?', 1),
                ('hey', 'Hey! What can I do for you?', 1),
                ('good morning', 'Good morning! How can I help you today?', 1),
                ('good afternoon', 'Good afternoon! How may I assist you?', 1),
                ('good evening', 'Good evening! How can I help you?', 1),
                ('how are you', 'I am doing great, thank you for asking! How can I help you?', 2),
                ('what is your name', 'I am your helpful assistant. How can I help you today?', 2),
                ('thank you', 'You are welcome! Is there anything else I can help you with?', 2),
                ('thanks', 'You are welcome! How else can I assist you?', 2),
                ('bye', 'Goodbye! Have a wonderful day!', 1),
                ('goodbye', 'Goodbye! Take care and have a great day!', 1),
                ('help', 'I am here to help you! Please tell me what you need assistance with.', 3),
                ('what can you do', 'I can help answer your questions and have conversations with you. What would you like to know?', 3),
                ('who are you', 'I am an AI assistant created to help answer your questions. How can I assist you?', 2),
                ('how old are you', 'I am a computer program, so I do not have an age. How can I help you today?', 2),
                ('where are you from', 'I exist in the digital world to help you. What can I do for you?', 2),
                ('what time is it', 'I cannot tell the current time, but I can help you with other questions!', 2),
                ('weather', 'I do not have access to weather information, but I can help you with other things!', 2),
                ('default', 'That is interesting! Could you tell me more about that? How can I help you?', 0)
            ]
            
            cursor.executemany('''
                INSERT INTO predefined_responses (pattern, response, priority)
                VALUES (%s, %s, %s)
            ''', default_responses)
        
        # Create indexes for better performance
        cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_conversations_timestamp 
            ON conversations(timestamp DESC)
        ''')
        
        cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_conversations_user_id 
            ON conversations(user_id)
        ''')
        
        cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_responses_priority 
            ON predefined_responses(priority DESC)
        ''')
        
        conn.commit()
        logger.info("Database initialized successfully with predefined responses")
        return True
        
    except psycopg2.Error as e:
        logger.error(f"Database initialization error: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()

def get_response_from_db(user_input):
    """Get response from predefined responses in database"""
    conn = get_db_connection()
    if not conn:
        return "I am having trouble connecting to my knowledge base. Please try again."
    
    try:
        cursor = conn.cursor(cursor_factory=RealDictCursor)
        
        # Get all predefined responses ordered by priority
        cursor.execute('''
            SELECT pattern, response, priority 
            FROM predefined_responses 
            ORDER BY priority DESC, id ASC
        ''')
        
        responses = cursor.fetchall()
        user_input_lower = user_input.lower().strip()
        
        # Find matching response
        for resp in responses:
            pattern = resp['pattern'].lower()
            if pattern == 'default':
                continue  # Skip default, use it as fallback
            
            # Check for exact match or if pattern is contained in input
            if pattern == user_input_lower or pattern in user_input_lower:
                return resp['response']
        
        # If no match found, return default response
        for resp in responses:
            if resp['pattern'].lower() == 'default':
                return resp['response']
        
        # Final fallback
        return "Thank you for your message! How can I help you today?"
        
    except psycopg2.Error as e:
        logger.error(f"Database query error: {e}")
        return "I encountered an error while processing your request. Please try again."
    finally:
        cursor.close()
        conn.close()

def save_conversation(user_input, system_reply, user_id='anonymous'):
    """Save conversation to database"""
    conn = get_db_connection()
    if not conn:
        return False
    
    try:
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO conversations (user_input, system_reply, user_id)
            VALUES (%s, %s, %s)
            RETURNING id, timestamp
        ''', (user_input, system_reply, user_id))
        
        result = cursor.fetchone()
        conn.commit()
        return result
        
    except psycopg2.Error as e:
        logger.error(f"Error saving conversation: {e}")
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()

@app.route('/')
def index():
    """Serve the main page"""
    return render_template('index.html')

@app.route('/api/send_message', methods=['POST'])
def send_message():
    """Handle incoming messages and return appropriate responses"""
    try:
        data = request.get_json()
        
        if not data or 'message' not in data:
            return jsonify({'error': 'Message is required'}), 400
        
        user_input = data['message'].strip()
        user_id = data.get('user_id', 'anonymous')
        
        if not user_input:
            return jsonify({'error': 'Message cannot be empty'}), 400
        
        # Get response from database
        system_reply = get_response_from_db(user_input)
        
        # Save conversation to database
        result = save_conversation(user_input, system_reply, user_id)
        
        if result:
            response = {
                'id': result[0],
                'user_input': user_input,
                'system_reply': system_reply,
                'timestamp': result[1].isoformat(),
                'user_id': user_id
            }
            return jsonify(response), 200
        else:
            # Still return response even if saving failed
            response = {
                'user_input': user_input,
                'system_reply': system_reply,
                'timestamp': datetime.now().isoformat(),
                'user_id': user_id
            }
            return jsonify(response), 200
            
    except Exception as e:
        logger.error(f"Send message error: {e}")
        return jsonify({'error': 'Internal server error'}), 500

@app.route('/api/get_conversations', methods=['GET'])
def get_conversations():
    """Retrieve conversation history"""
    try:
        user_id = request.args.get('user_id', 'anonymous')
        limit = min(int(request.args.get('limit', 50)), 100)
        
        conn = get_db_connection()
        if not conn:
            return jsonify({'error': 'Database connection failed'}), 500
        
        try:
            cursor = conn.cursor(cursor_factory=RealDictCursor)
            cursor.execute('''
                SELECT id, user_input, system_reply, timestamp, user_id
                FROM conversations
                WHERE user_id = %s
                ORDER BY timestamp DESC
                LIMIT %s
            ''', (user_id, limit))
            
            conversations = cursor.fetchall()
            
            result = []
            for conv in conversations:
                result.append({
                    'id': conv['id'],
                    'user_input': conv['user_input'],
                    'system_reply': conv['system_reply'],
                    'timestamp': conv['timestamp'].isoformat(),
                    'user_id': conv['user_id']
                })
            
            return jsonify({'conversations': result}), 200
            
        except psycopg2.Error as e:
            logger.error(f"Database select error: {e}")
            return jsonify({'error': 'Failed to retrieve conversations'}), 500
        finally:
            cursor.close()
            conn.close()
            
    except Exception as e:
        logger.error(f"Get conversations error: {e}")
        return jsonify({'error': 'Internal server error'}), 500

@app.route('/api/add_response', methods=['POST'])
def add_response():
    """Add new predefined response (admin feature)"""
    try:
        data = request.get_json()
        
        if not data or 'pattern' not in data or 'response' not in data:
            return jsonify({'error': 'Pattern and response are required'}), 400
        
        pattern = data['pattern'].strip().lower()
        response = data['response'].strip()
        priority = data.get('priority', 1)
        
        if not pattern or not response:
            return jsonify({'error': 'Pattern and response cannot be empty'}), 400
        
        conn = get_db_connection()
        if not conn:
            return jsonify({'error': 'Database connection failed'}), 500
        
        try:
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO predefined_responses (pattern, response, priority)
                VALUES (%s, %s, %s)
                RETURNING id
            ''', (pattern, response, priority))
            
            result = cursor.fetchone()
            conn.commit()
            
            return jsonify({
                'id': result[0],
                'pattern': pattern,
                'response': response,
                'priority': priority,
                'message': 'Response added successfully'
            }), 200
            
        except psycopg2.Error as e:
            logger.error(f"Error adding response: {e}")
            conn.rollback()
            return jsonify({'error': 'Failed to add response'}), 500
        finally:
            cursor.close()
            conn.close()
            
    except Exception as e:
        logger.error(f"Add response error: {e}")
        return jsonify({'error': 'Internal server error'}), 500

@app.route('/api/get_responses', methods=['GET'])
def get_responses():
    """Get all predefined responses (admin feature)"""
    try:
        conn = get_db_connection()
        if not conn:
            return jsonify({'error': 'Database connection failed'}), 500
        
        try:
            cursor = conn.cursor(cursor_factory=RealDictCursor)
            cursor.execute('''
                SELECT id, pattern, response, priority, created_at
                FROM predefined_responses
                ORDER BY priority DESC, pattern ASC
            ''')
            
            responses = cursor.fetchall()
            
            result = []
            for resp in responses:
                result.append({
                    'id': resp['id'],
                    'pattern': resp['pattern'],
                    'response': resp['response'],
                    'priority': resp['priority'],
                    'created_at': resp['created_at'].isoformat()
                })
            
            return jsonify({'responses': result}), 200
            
        except psycopg2.Error as e:
            logger.error(f"Error getting responses: {e}")
            return jsonify({'error': 'Failed to retrieve responses'}), 500
        finally:
            cursor.close()
            conn.close()
            
    except Exception as e:
        logger.error(f"Get responses error: {e}")
        return jsonify({'error': 'Internal server error'}), 500

@app.route('/api/health', methods=['GET'])
def health_check():
    """Health check endpoint"""
    conn = get_db_connection()
    if conn:
        conn.close()
        return jsonify({
            'status': 'healthy', 
            'database': 'connected',
            'message': 'Text reply system is running'
        }), 200
    else:
        return jsonify({
            'status': 'unhealthy', 
            'database': 'disconnected',
            'message': 'Database connection failed'
        }), 500

if __name__ == '__main__':
    # Initialize database on startup
    if init_database():
        logger.info("Starting Flask Text Reply System...")
        app.run(debug=True, host='0.0.0.0', port=5000)
    else:
        logger.error("Failed to initialize database. Exiting...")