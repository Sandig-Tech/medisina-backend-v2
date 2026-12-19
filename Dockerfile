
FROM alpine:latest

RUN apk add python3 py3-pip && \
	adduser -D medisina

WORKDIR /home/medisina

COPY . .

RUN pip3 install -r requirements.txt --break-system-packages
USER medisina
#EXPOSE 8787
CMD ["python3", "main.py"]
