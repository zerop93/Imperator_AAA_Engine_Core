FROM python:3.12-slim

WORKDIR /app

COPY systems_architecture/agents/blender/ /app/systems_architecture/agents/blender/
COPY systems_architecture/agents/unreal/ /app/systems_architecture/agents/unreal/
COPY systems_architecture/agents/sandbox/ /app/systems_architecture/agents/sandbox/

RUN chmod +x /app/systems_architecture/agents/sandbox/*.py

COPY docker/sandbox/entrypoint.sh /app/entrypoint.sh
RUN chmod +x /app/entrypoint.sh

ENTRYPOINT ["/app/entrypoint.sh"]
