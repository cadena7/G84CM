#!/usr/bin/env python3

'''
ESPEJO DEL GUIADOR DEL TEL84CM - CLASE DE MQTT
Version 0.2              28/noviembre/2026
Edgar Omar Cadena Zepeda
IA-UNAM-ENS
cadena@astro.unam.mx

Mecanismo para meter y sacar el espejo del guiador en el telescopio de 84cm.

El sistema consta de:
1 - Motor DC para meter o sacar espejo del guiador
2 - Interruptores límite N.A. (abierto y cerrado)


Ejemplos con Mosquitto:

Subscribirse a todos los topicos:
mosquitto_sub -h 192.168.0.4 -t oan/control/84cm/guiador/espejo/# -d

mosquitto_pub -h 192.168.0.4 -t oan/control/84cm/guiador/espejo/control -m INIT
mosquitto_pub -h 192.168.0.4 -t oan/control/84cm/guiador/espejo/control -m ESTADO
mosquitto_pub -h 192.168.0.4 -t oan/control/84cm/guiador/espejo/control -m METE
mosquitto_pub -h 192.168.0.4 -t oan/control/84cm/guiador/espejo/control -m SACA


Funciones Añadidas:
Ver. 0.2 - Reintento al arrancar sin broker y reconexión automática tras cortes.
Restaura la suscripción y publica el estado actualizado del espejo.
Las consultas locales se ejecutan en un hilo separado. Se descartan órdenes
retenidas y órdenes pendientes de sesiones anteriores.
'''



import subprocess
import time
from queue import Empty, Full, Queue
from threading import Event, Thread

import paho.mqtt.client as mqtt
import simplejson as json


MQTT_HOST = "192.168.0.239"
MQTT_CONTROL = "oan/control/84cm/guiador/espejo/control"
MQTT_ESTADO = "oan/control/84cm/guiador/espejo/estado"
COMANDOS = {
    "INIT": "INIT", "INICIO": "INIT", "METE": "METE", "SACA": "SACA",
    "STOP": "STOP", "PARA": "STOP", "ESTADO": "ESTADO", "STATUS": "ESTADO",
}
CAMPOS_ESTADO = (
    "ESPEJO_INIT", "ESPEJO_METIDO", "ESPEJO_SACADO",
    "ESPEJO_POS_DESEADA", "ESPEJO_ESTADO", "ESPEJO_STOP",
)


class PuenteEspejo:
    def __init__(self, client):
        self.client = client
        self.sesion = None
        self.suscripcion = None
        self.ordenes = Queue(maxsize=16)
        self.fin = Event()

    def on_connect(self, client, userdata, flags, rc):
        self.sesion = None
        self.suscripcion = None
        if rc != 0:
            print(f"[MQTT] Conexión rechazada ({rc})", flush=True)
            return
        resultado, mid = client.subscribe(MQTT_CONTROL)
        if resultado == mqtt.MQTT_ERR_SUCCESS:
            self.suscripcion = mid
        else:
            print(f"[MQTT] No se pudo solicitar suscripción ({resultado})", flush=True)

    def on_subscribe(self, client, userdata, mid, granted_qos):
        if mid != self.suscripcion:
            return
        self.suscripcion = None
        if not granted_qos or granted_qos[0] == 128:
            print("[MQTT] Suscripción de control rechazada", flush=True)
            return
        self.sesion = object()
        print(f"[MQTT] Suscrito a {MQTT_CONTROL}", flush=True)

    def on_disconnect(self, client, userdata, rc):
        self.sesion = None
        self.suscripcion = None
        if rc != 0:
            print(f"[MQTT] Conexión perdida ({rc}). Reintentando", flush=True)

    def on_message(self, client, userdata, msg):
        sesion = self.sesion
        if sesion is None or msg.topic != MQTT_CONTROL or msg.retain:
            return
        try:
            comando = COMANDOS.get(msg.payload.decode("utf-8").strip().upper())
        except UnicodeDecodeError:
            return
        if comando is not None:
            try:
                self.ordenes.put_nowait((sesion, comando))
            except Full:
                print(f"[ESPEJO] Cola llena. Orden descartada: {comando}", flush=True)

    def consulta_espejo(self, comando):
        return subprocess.run(
            ["nc", "localhost", "7777"],
            input=comando.encode("utf-8"),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=5,
            check=True,
        ).stdout

    def publica_estado(self, sesion):
        estado = json.loads(self.consulta_espejo("ESTADO").decode("utf-8"))
        payload = json.dumps(
            {campo: estado[campo] for campo in CAMPOS_ESTADO},
            separators=(",", ":"), sort_keys=True,
        )
        if self.sesion is sesion:
            resultado = self.client.publish(MQTT_ESTADO, payload, retain=True)
            if resultado.rc != mqtt.MQTT_ERR_SUCCESS:
                print(f"[MQTT] No se publicó el estado ({resultado.rc})", flush=True)

    def trabaja(self):
        ultima_sesion = None
        proximo_estado = 0
        while not self.fin.is_set():
            try:
                sesion_orden, comando = self.ordenes.get(timeout=0.2)
            except Empty:
                sesion_orden, comando = None, None

            sesion = self.sesion
            if sesion is None or self.fin.is_set():
                continue
            try:
                if sesion_orden is sesion:
                    if comando != "ESTADO":
                        self.consulta_espejo(comando)
                    proximo_estado = 0
                if self.sesion is sesion and (
                    sesion is not ultima_sesion or time.monotonic() >= proximo_estado
                ):
                    ultima_sesion = sesion
                    proximo_estado = time.monotonic() + 2
                    self.publica_estado(sesion)
            except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError) as error:
                print(f"[ESPEJO] Falló la comunicación local: {error}", flush=True)


def main():
    time.sleep(7)
    client = mqtt.Client()
    puente = PuenteEspejo(client)
    client.on_connect = puente.on_connect
    client.on_subscribe = puente.on_subscribe
    client.on_disconnect = puente.on_disconnect
    client.on_message = puente.on_message
    client.reconnect_delay_set(min_delay=1, max_delay=30)
    client.connect_async(MQTT_HOST, 1883, keepalive=15)

    trabajador = Thread(target=puente.trabaja, name="espejo-local", daemon=True)
    trabajador.start()
    try:
        client.loop_forever(retry_first_connection=True)
    except KeyboardInterrupt:
        pass
    finally:
        puente.fin.set()
        client.disconnect()
        trabajador.join()


if __name__ == "__main__":
    main()
