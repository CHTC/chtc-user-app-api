FROM python:3.12-alpine

EXPOSE 8000

# Set the working directory
WORKDIR /app

COPY requirements.txt requirements.txt
RUN pip install -r requirements.txt

COPY userapp ./userapp
COPY alembic.ini alembic.ini
COPY alembic ./alembic

ENV PYTHON_ENV=production

# Addresses uvicorn accepts X-Forwarded-For from: the private ranges cluster networks use.
# Set this to the cluster's pod network where it is known.
ENV FORWARDED_ALLOW_IPS=127.0.0.1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,100.64.0.0/10,fc00::/7

CMD ["uvicorn", "userapp.main:create_app", "--host", "0.0.0.0", "--proxy-headers", "--factory"]
