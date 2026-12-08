import logging
import os
import threading
import time
from waitress import serve
from .app import create_app

logging.basicConfig(level=logging.INFO)
app = create_app()

def scheduler():
    while True:
        try:
            app.extensions['refresh_due']()
        except Exception:
            logging.exception('Scheduler tick failed')
        time.sleep(10)

threading.Thread(target=scheduler, name='refresh-scheduler', daemon=True).start()
serve(app, host=os.getenv('BIND_HOST', '0.0.0.0'), port=int(os.getenv('PORT', '8000')), max_request_body_size=5_000_000)
