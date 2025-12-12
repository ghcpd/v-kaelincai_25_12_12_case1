from flask import Flask, request, jsonify
import time
import uuid

app = Flask('mock_calendar')

@app.route('/events', methods=['POST'])
def create_event():
    body = request.json or {}
    mode = request.headers.get('X-Mock-Mode')
    # delay mode
    if mode == 'delay':
        time.sleep(3)
    if mode == 'fail':
        return jsonify({'error': 'upstream failure'}), 500
    if mode == 'timeout':
        time.sleep(5)
    event_id = str(uuid.uuid4())
    return jsonify({'event_id': event_id}), 201

@app.route('/events/<event_id>/cancel', methods=['POST'])
def cancel_event(event_id):
    mode = request.headers.get('X-Mock-Mode')
    if mode == 'fail':
        return jsonify({'error': 'cancel failed'}), 500
    return jsonify({'event_id': event_id, 'status': 'canceled'})

if __name__ == '__main__':
    app.run(port=5001)
