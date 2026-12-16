FROM python:3.12-alpine

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app

# install deps first (better cache)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# copy source code
COPY . .

# run entry point
RUN chmod +x entrypoint.sh
ENTRYPOINT ["./entrypoint.sh"]

# open ports
EXPOSE 8000
# CMD ["python", "-m", "src.main"]
