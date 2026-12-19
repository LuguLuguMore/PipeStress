FROM simvia/code_aster:stable

COPY docker/aster_worker/worker.py /opt/aster_worker/worker.py

EXPOSE 8100

CMD ["bash", "-c", "source /opt/activate.sh && exec python3 /opt/aster_worker/worker.py"]
