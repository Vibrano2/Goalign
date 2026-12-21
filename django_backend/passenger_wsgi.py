import os
import sys

# Add the project directory to sys.path
PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
if PROJECT_DIR not in sys.path:
    sys.path.insert(0, PROJECT_DIR)

# Passenger is the production entry point: always run production
# settings. Never let an environment variable select development
# settings here (DEBUG + mock finance + wildcard hosts/CORS would be
# an unauthenticated-takeover combination, audit M6).
os.environ['DJANGO_SETTINGS_MODULE'] = 'config.settings.production'

# Expose WSGI application for Phusion Passenger
from django.core.wsgi import get_wsgi_application
application = get_wsgi_application()
