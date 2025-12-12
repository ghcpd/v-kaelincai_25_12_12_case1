from flask import Flask, request, jsonify
import uuid
from .models import Appointment, InMemoryDB
from .outbox import OutboxProcessor
from .logging import structured_log


def create_app(calendar_base=None):
    app = Flask(__name__)
    db = InMemoryDB()
    outbox = OutboxProcessor(db, calendar_base or 'http://localhost:5001')

    @app.route('/health', methods=['GET'])
    def health():
        return jsonify({'status': 'ok'})

    @app.route('/v2/appointments', methods=['POST'])
    def create_appointment():
        body = request.json or {}
        idemp = request.headers.get('Idempotency-Key')
        # Basic validation
        required = ['user_id', 'start', 'end']
        for r in required:
            if r not in body:
                return jsonify({'error': f'missing {r}'}), 400
        # If idempotency key exists, try to find existing appt
        if idemp:
            for appt in db.appointments.values():
                if appt.idempotency_key == idemp:
                    structured_log('INFO', 'idempotent_replay', idempotency_key=idemp, appointment_id=appt.appointment_id)
                    return jsonify(appt.to_dict()), 200
        appointment_id = str(uuid.uuid4())
        appt = Appointment(appointment_id=appointment_id, user_id=body['user_id'], start=body['start'], end=body['end'], status='pending', idempotency_key=idemp)
        db.insert_appointment(appt)
        # enqueue calendar scheduling to outbox
        # include test-injection header if present to control mock behavior
        mock_mode = request.headers.get('X-Mock-Mode')
        payload = {'user_id': body['user_id'], 'start': body['start'], 'end': body['end'], 'appointment_id': appointment_id}
        if mock_mode:
            payload['mock_mode'] = mock_mode
        db.enqueue_outbox(appointment_id, 'schedule_calendar', payload)
        # process outbox synchronously for simplicity in this POC
        outbox.process_one()
        appt = db.get_appointment(appointment_id)
        structured_log('INFO', 'appointment_created', appointment_id=appointment_id, status=appt.status)
        return jsonify(appt.to_dict()), 201

    @app.route('/v2/appointments/<appointment_id>', methods=['GET'])
    def get_appointment(appointment_id):
        appt = db.get_appointment(appointment_id)
        if not appt:
            return jsonify({'error': 'not found'}), 404
        return jsonify(appt.to_dict())

    @app.route('/v2/appointments/<appointment_id>/cancel', methods=['POST'])
    def cancel_appointment(appointment_id):
        appt = db.get_appointment(appointment_id)
        if not appt:
            return jsonify({'error': 'not found'}), 404
        # If scheduled, try to cancel calendar
        if appt.status == 'scheduled' and appt.calendar_event_id:
            try:
                import requests
                r = requests.post(f"{outbox.calendar_base}/events/{appt.calendar_event_id}/cancel", timeout=2)
                r.raise_for_status()
            except Exception as e:
                structured_log('ERROR', 'cancel_failed', appointment_id=appointment_id, error=str(e))
                return jsonify({'error': 'cancel failed', 'detail': str(e)}), 502
        appt.status = 'canceled'
        db.insert_appointment(appt)
        structured_log('INFO', 'appointment_canceled', appointment_id=appointment_id)
        return jsonify(appt.to_dict())

    # lightweight admin endpoints for test control
    @app.route('/admin/outbox/process', methods=['POST'])
    def admin_process():
        res = outbox.process_one()
        return jsonify(res or {'status': 'empty'})

    @app.route('/admin/inspect', methods=['GET'])
    def admin_inspect():
        return jsonify({
            'appointments': {k: v.to_dict() for k, v in db.appointments.items()},
            'outbox': db.outbox
        })

    return app


if __name__ == '__main__':
    create_app().run(port=5000)
