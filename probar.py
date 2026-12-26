"""Ensayo sin claves: un Metaculus de mentira y un Claude de mentira en esta PC.

  python probar.py         todas las pruebas (segundos, no gasta nada)
  python probar.py --real  una vuelta entera con el Claude de verdad contra el Metaculus de mentira
"""
import concurrent.futures, contextlib, http.server, json, os, re, shutil, subprocess, sys, tempfile, threading, time, unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
os.environ["METACULUS_API"] = "http://127.0.0.1:1"  # si algo se escapa, no llega a ningún lado
import bot

with open(os.path.join(AQUI, "ejemplos.json"), encoding="utf-8") as f:
    EJEMPLOS = json.load(f)
with open(os.path.join(AQUI, "config.json"), encoding="utf-8") as f:
    CFG = json.load(f)

FALSO = r'''
import json, os, sys, time
modo = os.environ.get("FALSO_CLAUDE", "bien"); texto = sys.stdin.buffer.read().decode()
with open(os.environ["TEMP" if os.name == "nt" else "HOME"] + "/llamadas_falso.txt", "a") as f:
    f.write(json.dumps({"token": "METACULUS_TOKEN" in os.environ, "menciones": os.environ.get("CLAUDE_CODE_DISABLE_FILE_MENTIONS"), "args": sys.argv[1:]}) + "\n")
def fin(**k):
    print(json.dumps({"type": "result", "subtype": "success", "is_error": False, "total_cost_usd": 0.12,
                      "modelUsage": {"x": {"webSearchRequests": 0 if modo == "sin_buscar" else 3}}, **k})); sys.exit()
if modo == "sin_credito": fin(is_error=True, total_cost_usd=0, result="Credit balance is too low")
if modo == "tope": fin(subtype="error_max_budget_usd", is_error=True, total_cost_usd=0.51)
if modo == "cobra" and "cyclone" in texto: fin(is_error=True, total_cost_usd=0.5, result="overloaded")
if modo == "cuelga": time.sleep(20)
if modo == "muere_siempre" and "cyclone" in texto: sys.exit(1)
if modo == "envenenada" and "cyclone" in texto: fin(is_error=True, total_cost_usd=0, result="error")
if modo == "basura": fin(result="No sé.")
if modo == "deforme": fin(result="```json\n{\"values\": [1], \"options\": 3, \"percentiles\": \"x\"}\n```")
if modo == "fuera": fin(result="```json\n{\"probability\": 777, \"options\": {\"a\": 777}, \"values\": {\"777\": 777}, \"percentiles\": {\"1\": 777}}\n```")
if modo == "texto": fin(result="```json\n{\"probability\": \"0.777\", \"options\": \"777\", \"values\": \"777\", \"percentiles\": 777}\n```")
if modo == "polymarket": fin(result="Ver https://gamma-api.polymarket.com/x\n```json\n{\"probability\": 0.777}\n```")
if modo in ("cuotas", "cuotas_y_muere") and "Do not look for betting odds" not in " ".join(sys.argv): fin(result="Kalshi da 77.7 %.\n```json\n{\"probability\": 0.777}\n```")
if modo == "veto_caro": fin(total_cost_usd=1.53, result="Kalshi da 77.7 %." if "Do not look for betting odds" not in " ".join(sys.argv) else "No sé.")
if modo in ("muere", "cuotas_y_muere"): sys.exit(1)
if '"probability"' in texto: d = {"probability": 0.2}
elif '"options"' in texto: d = {"options": {"Arsenal": 0.4, "Manchester City": 0.3, "Liverpool": 0.2, "Other": 0.1}}
elif '"values"' in texto: d = {"values": {str(i): 0.06 for i in range(15)}, "above": 0.1}
else: d = {"percentiles": dict(zip("1 5 10 20 30 40 50 60 70 80 90 95 99".split(), [3.6,3.8,3.9,4,4.05,4.1,4.15,4.2,4.25,4.3,4.4,4.5,4.8]))}
fin(result="Razones.\n```json\n" + json.dumps(d) + "\n```")
'''


class Metaculus:
    """Guarda lo que recibe y falla a pedido."""

    def __init__(self, preguntas):
        self.q = {p["id"]: json.loads(json.dumps(p)) for p in preguntas}
        self.pronosticos, self.comentarios, self.falla = [], [], set()
        yo = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def dar(self, codigo, d):
                b = json.dumps(d).encode()
                try:
                    self.send_response(codigo), self.send_header("Content-Length", str(len(b))), self.end_headers()
                    self.wfile.write(b)
                except OSError:
                    pass

            def do_GET(self):
                if "caido" in yo.falla:
                    return self.dar(503, {})
                if self.headers["Authorization"] != "Token de-mentira":
                    return self.dar(401, {"detail": "Invalid token."})
                ruta = self.path.split("?")[0].strip("/").split("/")
                posts = [{"id": 1000 + i, "question": dict(q)} for i, q in yo.q.items()]
                if len(ruta) == 2 and "with_cp=true" not in self.path:  # como el servidor real (posts/serializers.py)
                    for p in posts:
                        p["question"].pop("my_forecasts", None)
                if len(ruta) == 2:
                    return self.dar(200, {"results": posts, "next": None})
                self.dar(200, next(p for p in posts if p["id"] == int(ruta[2])))

            def do_POST(self):
                d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if "caido" in yo.falla:
                    return self.dar(503, {})
                if "forecast" in self.path:
                    if "rechaza" in yo.falla:
                        return self.dar(400, {"error": "cdf 0.123"})
                    if "corta_antes" in yo.falla:
                        return self.dar(502, {})
                    yo.pronosticos.append(d[0])
                    yo.q[d[0]["question"]]["my_forecasts"]["latest"] = {"forecast_values": [1]}
                    if "corta_despues" in yo.falla:  # lo guardó, pero la respuesta no llega
                        time.sleep(2.5)
                    return self.dar(201, {})
                if "comentario" in yo.falla:
                    return self.dar(500, {})
                yo.comentarios.append(d)
                self.dar(201, {"id": 1})

        self.s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.s.server_port}/api"
        threading.Thread(target=self.s.serve_forever, daemon=True).start()


TURNO = threading.Lock()


@contextlib.contextmanager
def prestado(estado, puntajes=None):
    """Cambia dónde guarda bot.py y de dónde saca los puntajes. De a una prueba por vez: corren cinco juntas y bot es uno solo."""
    with TURNO:
        antes = bot.ESTADO, bot.puntajes
        bot.ESTADO, bot.puntajes = estado, puntajes or bot.puntajes
        try:
            yield
        finally:
            bot.ESTADO, bot.puntajes = antes


class Corridas(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.t.cleanup)
        self.falso = os.path.join(self.t.name, "falso.py")
        with open(self.falso, "w", encoding="utf-8") as f:
            f.write(FALSO)
        self.m = Metaculus(EJEMPLOS)
        self.addCleanup(self.m.s.shutdown)

    def correr(self, falso="bien", matar=False, torneo="x", **env):
        base = {**os.environ, "GITHUB_ACTIONS": None, "GITHUB_OUTPUT": None,  # que dé igual en una PC que en GitHub
                "METACULUS_API": self.m.url, "METACULUS_TOKEN": "de-mentira", "ANTHROPIC_API_KEY": "de-mentira",
                "BOT_ESTADO": os.path.join(self.t.name, "estado.json"), "BOT_CLAUDE": json.dumps([sys.executable, self.falso]),
                "FALSO_CLAUDE": falso, "TEMP": self.t.name, "HOME": self.t.name, **env}
        orden, env = [sys.executable, os.path.join(AQUI, "bot.py"), "correr", "--torneo", torneo], {k: v for k, v in base.items() if v is not None}
        if matar:  # lo corta en medio de una pregunta, como GitHub a los 55 minutos
            antes, p = len(self.llamadas()), subprocess.Popen(orden, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            while len(self.llamadas()) == antes and p.poll() is None:
                time.sleep(0.05)
            p.kill()
            return p.wait()
        r = subprocess.run(orden, capture_output=True, env=env, timeout=100)
        self.salida = r.stdout.decode("utf-8") + r.stderr.decode("utf-8", "replace")
        self.assertNotIn("Traceback", self.salida)
        return r.returncode

    def llamadas(self):
        p = os.path.join(self.t.name, "llamadas_falso.txt")
        if not os.path.exists(p):
            return []
        with open(p) as f:
            return [json.loads(x) for x in f]

    def estado(self):
        with open(os.path.join(self.t.name, "estado.json"), encoding="utf-8") as f:
            return json.load(f)

    def poner_gasto(self, usd):
        with open(os.path.join(self.t.name, "estado.json"), "w", encoding="utf-8") as f:
            json.dump({"gasto": {bot.mes(): usd}, "preguntas": {}, "avisos": {}}, f)

    def test_de_punta_a_punta_y_una_sola_vez(self):
        self.assertEqual(self.correr(), 0, )
        self.assertEqual(len(self.m.pronosticos), 4)
        self.assertEqual(len(self.m.comentarios), 4)
        self.assertTrue(all(c["is_private"] and c["included_forecast"] for c in self.m.comentarios))
        self.assertAlmostEqual(self.estado()["gasto"][bot.mes()], 0.48)
        self.assertFalse(any(l["token"] for l in self.llamadas()), "el agente vio la clave de Metaculus")
        self.assertNotIn("0.2", self.salida.replace("0.20", ""), "el registro público muestra el pronóstico")
        self.assertEqual(self.correr(), 0)
        self.assertEqual((len(self.m.pronosticos), len(self.llamadas())), (4, 4))

    def test_estado_perdido_no_repite(self):
        self.correr()
        os.remove(os.path.join(self.t.name, "estado.json"))
        self.correr()
        self.assertEqual((len(self.m.pronosticos), len(self.llamadas())), (4, 4))

    def test_sin_dato_de_pronostico_previo_no_envia(self):
        for q in self.m.q.values():
            del q["my_forecasts"]
        self.assertEqual(self.correr(), 1)
        self.assertEqual((self.m.pronosticos, self.llamadas()), ([], []))

    def test_falta_clave(self):
        for nombre in ("METACULUS_TOKEN", "ANTHROPIC_API_KEY"):
            self.assertEqual(self.correr(**{nombre: None}), 1)
            self.assertIn("falta " + nombre, self.salida)
        self.assertEqual(self.correr(ANTHROPIC_API_KEY=None), 0)  # segundo aviso del día: no manda otro correo
        self.assertEqual((self.m.pronosticos, self.llamadas()), ([], []))

    def test_clave_de_metaculus_equivocada(self):
        self.assertEqual(self.correr(METACULUS_TOKEN="otra"), 1)
        self.assertIn("401", self.salida)
        self.assertEqual(self.llamadas(), [])

    def test_tope_del_mes_frena_antes(self):
        self.poner_gasto(90 - CFG["tope_usd_por_pregunta"] - 0.2)  # entran dos de 0,12; la tercera pasaría de 90 con su reserva
        self.assertEqual(self.correr(), 1)
        self.assertIn("tope del mes", self.salida)
        self.assertEqual(len(self.llamadas()), 2)
        self.assertLessEqual(self.estado()["gasto"][bot.mes()], 90)

    def test_tope_propio_de_un_torneo(self):
        cfg = {"tope_usd_por_mes": 90, "tope_usd_por_pregunta": 1, "topes_usd_por_mes_de_cada_torneo": {"minibench": 35}}
        e = {"gasto": {}}
        bot.anotar_gasto(e, bot.mes(), "minibench", 34.5)
        self.assertIn("minibench", bot.tope_alcanzado(e, cfg, "minibench"))
        self.assertIsNone(bot.tope_alcanzado(e, cfg, 33232))
        bot.anotar_gasto(e, bot.mes(), 33232, 55)
        self.assertEqual(bot.tope_alcanzado(e, cfg, 33232), bot.mes())

    def test_avisa_si_se_pierde_una_pregunta(self):
        for modo in ("basura", "deforme", "sin_buscar"):
            with self.subTest(modo):
                self.assertEqual(self.correr(modo), 0)  # queda otro intento
                self.assertEqual(self.correr(modo), 1)
                self.assertIn("se perdió", self.salida)
                self.assertEqual(self.m.pronosticos, [])
                os.remove(os.path.join(self.t.name, "estado.json"))

    def test_avisa_el_silencio_y_los_60_dias(self):
        self.m.q.clear()
        self.assertEqual(self.correr(ULTIMO_COMMIT=str(int(time.time()))), 0)
        e = self.estado()
        e["ultimo_envio"] = "2026-01-01T00:00:00+00:00"
        with open(os.path.join(self.t.name, "estado.json"), "w", encoding="utf-8") as f:
            json.dump(e, f)
        self.assertEqual(self.correr(), 1)
        self.assertIn("no se envía ningún", self.salida)
        self.assertEqual(self.correr(), 0)
        self.assertEqual(self.correr(ULTIMO_COMMIT=str(int(time.time()) - 51 * 86400)), 1)
        self.assertIn("60 días", self.salida)

    def test_puntajes_y_revision_diaria(self):
        base = next(iter(self.m.q.values()))
        def q(i, estado, mio, notas=None, resolucion=None):
            return {**base, "id": i, "status": estado, "resolution": resolucion, "question_weight": 0.7,
                    "actual_resolve_time": "2027-02-03T10:00:00Z", "actual_close_time": "2027-01-30T10:00:00Z",
                    "my_forecasts": {"latest": {"x": 1} if mio else None, "score_data": notas or {}}}
        self.m.q = {f["id"]: f for f in [q(1, "resolved", True, {"spot_peer_score": 5.5}, "yes"), q(2, "resolved", False),
            q(3, "resolved", True, None, "annulled"), q(4, "closed", True), q(5, "upcoming", False),
            q(6, "resolved", True, {"spot_peer_archived_score": -3}, "no"), q(7, "resolved", True, None, "no")]}
        env = {**os.environ, "METACULUS_API": self.m.url, "METACULUS_TOKEN": "de-mentira"}
        r = subprocess.run([sys.executable, os.path.join(AQUI, "bot.py"), "puntajes", "--torneo", "x"], cwd=self.t.name,
                           env=env, capture_output=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(os.path.join(self.t.name, "puntajes-x.csv"), encoding="utf-8") as f:
            filas = [x.strip().split(",") for x in f][1:]
        self.assertEqual([(x[0], x[3], x[4]) for x in filas], [("1", "ok", "5.5"), ("2", "sin_pronostico", ""),
            ("3", "anulada", ""), ("4", "pendiente", ""), ("6", "ok", "-3"), ("7", "sin_puntaje", "")])
        self.assertEqual(filas[0][1:3] + filas[0][5:], ["2027-01-30", "2027-02-03", "0.7"])
        self.m.q = {i: q(i, "resolved", True, {"spot_peer_score": -13}, "yes") for i in range(100, 145)}
        salida = os.path.join(self.t.name, "salida.txt")
        self.assertEqual(self.correr(GITHUB_OUTPUT=salida), 1)
        self.assertIn("error de programa", self.salida)
        self.assertTrue(os.path.exists(os.path.join(self.t.name, "resumen.json")) and os.path.exists(salida))
        self.assertEqual(self.correr(), 0)  # una vez por día

    def test_resumen_sin_pronosticos(self):
        self.correr()
        with open(os.path.join(self.t.name, "resumen.json"), encoding="utf-8") as f:
            d = json.load(f)
        self.assertEqual({r["torneo"] for r in d["preguntas"].values()}, {"x"})
        self.assertAlmostEqual(d["gasto"][bot.mes() + " x"], 0.48)
        self.assertNotIn("envio", json.dumps(d))

    def test_avisa_costo_promedio_y_recordatorio(self):
        self.m.q.clear()
        cfg = {"recordatorios": {"2026-01-01": "Toca algo."}, "usd_promedio_para_avisar": 0.42, "torneos": [], "tendria_que_haber_preguntas": {}}
        e = {"gasto": {}, "avisos": {}, "preguntas": {str(i): {"usd": 0.5} for i in range(40)}}
        with prestado(os.path.join(self.t.name, "otro", "estado.json")):
            self.assertEqual(bot.revision_diaria(e, cfg), 1)
        self.assertEqual(set(e["avisos"]), {"recordatorio 2026-01-01", "costo"})

    def test_un_torneo_no_tapa_a_otro(self):
        """Uno envía bien; el otro cierra preguntas sin pronóstico; un tercero no existe. Tiene que avisar por los dos."""
        def filas(t):
            if t == "vacio":
                return []
            return [{"estado": "sin_pronostico" if t == "largo" and i < 3 else "pendiente", "cierra": "2026-12-20", "puntaje": ""}
                    for i in range(20)]
        cfg = {"recordatorios": {}, "usd_promedio_para_avisar": 1, "torneos": ["corto", "largo", "vacio"],
               "puntaje_medio_para_buscar_un_error": -12, "tendria_que_haber_preguntas": {"vacio": {"desde": "2026-12-01", "margen_dias": 0}}}
        e = {"gasto": {}, "avisos": {}, "preguntas": {}, "desde": {"corto": "2026-12-01", "largo": "2026-12-01"}}
        with prestado(os.path.join(self.t.name, "otro2", "estado.json"), filas):
            self.assertEqual(bot.revision_diaria(e, cfg), 1)
        self.assertEqual(set(e["avisos"]), {"perdidas largo", "vacío vacio"})

    def test_a_mano_nunca_verde_con_un_problema(self):
        for _ in range(2):
            self.assertEqual(self.correr(METACULUS_TOKEN=None, A_MANO="true"), 1)
        self.assertEqual(self.correr(METACULUS_TOKEN=None), 0)

    def test_el_registro_no_muestra_el_pronostico_en_los_errores(self):
        for modo in ("fuera", "texto", "polymarket"):
            self.correr(modo)
            self.assertNotIn("777", self.salida)
            self.assertEqual(self.m.pronosticos, [])
            os.remove(os.path.join(self.t.name, "estado.json"))
        self.m.falla.add("rechaza")
        self.correr()
        self.assertIn("cdf #.###", self.salida)

    def test_avisa_si_arranca_sin_memoria(self):
        self.assertEqual(self.correr(GITHUB_ACTIONS="true"), 1)
        self.assertIn("sin memoria", self.salida)
        self.assertEqual(len(self.m.pronosticos), 4)  # avisa, pero trabaja
        self.assertEqual(self.correr(GITHUB_ACTIONS="true"), 0)

    def test_a_mano_sin_ningun_envio_es_rojo(self):
        self.assertEqual(self.correr("sin_buscar", A_MANO="true"), 1)
        self.assertIn("no se envió ninguna", self.salida)

    def test_un_torneo_que_falla_no_corta_la_revision(self):
        def filas(t):
            if t == "malo":
                raise bot.Rechazo("400")
            return [{"estado": "sin_pronostico", "cierra": "2026-12-20", "puntaje": ""}] * 5
        cfg = {"recordatorios": {}, "usd_promedio_para_avisar": 1, "torneos": ["malo", "bueno"],
               "puntaje_medio_para_buscar_un_error": -12, "tendria_que_haber_preguntas": {}}
        e = {"gasto": {}, "avisos": {}, "preguntas": {}, "desde": {"bueno": "2026-12-01"}}
        with prestado(os.path.join(self.t.name, "otro3", "estado.json"), filas):
            self.assertEqual(bot.revision_diaria(e, cfg), 1)
            self.assertTrue(os.path.exists(os.path.join(self.t.name, "otro3", "resumen.json")))
        self.assertEqual(set(e["avisos"]), {"perdidas bueno"})

    def test_avisa_una_racha_y_lo_que_llega_tarde(self):
        dia = lambda atras: (bot.ahora() - bot.dt.timedelta(days=atras)).strftime("%Y-%m-%d")
        fila = lambda estado, atras: {"estado": estado, "cierra": dia(atras), "dia": dia(atras), "puntaje": 1 if estado == "ok" else ""}
        bien = [fila("ok", 30)] * 300
        casos = {"racha": (bien + [fila("sin_pronostico", 3)] * 3, True), "tarde": ([fila("sin_puntaje", 3)] * 3 + bien[:15], True),
                 "sueltas": (bien + [fila("sin_pronostico", 3)] * 2, False), "sin nota todavía": ([fila("sin_puntaje", 0)] * 9, False),
                 "racha vieja, ya diluida": ([fila("sin_pronostico", 40)] * 9 + bien, False),
                 "goteo": ([fila("sin_pronostico", 40)] * 40 + bien, True)}
        cfg = {"recordatorios": {}, "usd_promedio_para_avisar": 1, "torneos": ["x"], "puntaje_medio_para_buscar_un_error": -12,
               "tendria_que_haber_preguntas": {}}
        os.makedirs(os.path.join(self.t.name, "e"))
        for nombre, (filas, avisa) in casos.items():
            with self.subTest(nombre), prestado(os.path.join(self.t.name, "e", "estado.json"), lambda t: filas):
                e = {"gasto": {}, "preguntas": {}, "avisos": {}, "desde": {"x": dia(60)}}
                self.assertEqual(bot.revision_diaria(e, cfg), int(avisa))
                self.assertEqual(set(e["avisos"]), {"perdidas x"} if avisa else set())

    def test_de_a_una_cuando_comparten_el_bot(self):
        adentro, vistos = [], []
        def usar(n):
            with prestado(str(n)):
                adentro.append(n), time.sleep(0.02)
                vistos.append((len(adentro), bot.ESTADO == str(n))), adentro.remove(n)
        hilos = [threading.Thread(target=usar, args=(n,)) for n in range(5)]
        for h in hilos: h.start()
        for h in hilos: h.join()
        self.assertEqual(vistos, [(1, True)] * 5)

    def test_avisa_si_un_torneo_o_una_ronda_no_tiene_preguntas(self):
        plan = CFG["tendria_que_haber_preguntas"]
        for torneo, hoy, inicio in (("33232", "2027-01-27", None), ("33232", "2027-01-28", "2027-01-25"), ("33232", "2027-06-01", "2027-01-25"),
                                    ("minibench", "2026-12-27", None), ("minibench", "2026-12-29", None),
                                    ("minibench", "2026-12-30", "2026-12-28"), ("minibench", "2027-01-10", "2026-12-28"),
                                    ("minibench", "2027-01-12", None), ("minibench", "2027-01-13", "2027-01-11")):
            self.assertEqual(bot.empezo_hace_rato(plan[torneo], hoy), inicio, (torneo, hoy))
        self.assertIsNone(bot.empezo_hace_rato(None, "2027-01-28"))
        self.assertLessEqual({str(t) for t in CFG["torneos"]}, set(plan))
        dia = lambda atras: (bot.ahora() - bot.dt.timedelta(days=atras)).strftime("%Y-%m-%d")
        cfg = {"recordatorios": {}, "usd_promedio_para_avisar": 1, "torneos": ["m"], "puntaje_medio_para_buscar_un_error": -12,
               "tendria_que_haber_preguntas": {"m": {"desde": dia(17), "margen_dias": 2, "cada_dias": 14}}}  # la ronda empezó hace 3
        for nombre, cierres, avisa in (("ninguna", [], True), ("solo las de la ronda anterior", [15, 9], True), ("de esta", [15, 2], False)):
            with self.subTest(nombre), prestado(os.path.join(self.t.name, "v", "estado.json"),
                                                lambda t: [{"estado": "pendiente", "cierra": dia(n), "dia": "", "puntaje": ""} for n in cierres]):
                e = {"gasto": {}, "preguntas": {}, "avisos": {}, "desde": {"m": dia(60)}}
                self.assertEqual((bot.revision_diaria(e, cfg), set(e["avisos"])), (int(avisa), {"vacío m"} if avisa else set()))

    def test_las_de_practica_no_cuentan(self):
        for q in self.m.q.values():
            q["title"] = "[PRACTICE] " + q["title"]
        self.assertEqual(self.correr(), 0)
        self.assertEqual((self.llamadas(), self.m.pronosticos), ([], []))
        self.assertIn("es de práctica", self.salida)
        self.correr(torneo=bot.AREA_DE_PRUEBA)  # en el ensayo sí, si las llaman así
        self.assertEqual(len(self.m.pronosticos), 4)

    def test_pasada_la_hora_de_puntuar_no_gasta(self):
        for q in self.m.q.values():
            q["spot_scoring_time"] = (bot.ahora() - bot.dt.timedelta(minutes=1)).isoformat()
        self.assertEqual(self.correr(), 0)
        self.assertEqual((self.llamadas(), self.m.pronosticos), ([], []))
        self.correr(torneo=bot.AREA_DE_PRUEBA)  # el ensayo no tiene puntaje: vale mientras esté abierta
        self.assertEqual(len(self.m.pronosticos), 4)
        with open(os.path.join(AQUI, ".github", "workflows", "bot.yml"), encoding="utf-8") as f:
            self.assertIn(f"--torneo {bot.AREA_DE_PRUEBA}'", f.read())

    def test_primero_lo_que_se_puntua_antes(self):
        def en(m):
            return (bot.ahora() + bot.dt.timedelta(minutes=m)).isoformat()
        q = {"scheduled_close_time": en(100)}
        self.assertAlmostEqual(bot.minutos_utiles(q, "x"), 100, 0)
        self.assertAlmostEqual(bot.minutos_utiles({**q, "spot_scoring_time": en(30)}, "x"), 30, 0)
        self.assertAlmostEqual(bot.minutos_utiles({**q, "spot_scoring_time": en(-30)}, "x"), -30, 0)

    def test_vedados_con_subdominios(self):
        self.correr()
        a = self.llamadas()[0]["args"]
        for d in ("polymarket.com", "metaculus.com", "kalshi.com"):
            self.assertIn(f"WebFetch(domain:{d})", a[a.index("--disallowedTools") + 1].split(","))
            self.assertIn(f"WebFetch(domain:*.{d})", a[a.index("--disallowedTools") + 1].split(","))
            for con_cuotas in (True, False):
                self.assertIn(f'"{d}"', bot.consigna("2027-01-01", con_cuotas).split("blocked_domains to")[1].split("]")[0])

    def test_un_descarte_por_veto_no_pierde_la_pregunta(self):
        self.assertEqual(self.correr("cuotas"), 0)  # todo en la misma corrida: la segunda vez va sin buscar cuotas
        self.assertEqual((len(self.m.pronosticos), len(self.llamadas())), (4, 8))
        self.assertNotIn("77.7", self.salida)
        self.assertAlmostEqual(self.estado()["gasto"][bot.mes()], 0.96)
        self.assertEqual({(r["estado"], r["intentos"], r["vedadas"]) for r in self.estado()["preguntas"].values()}, {("enviado", 2, 1)})

    def test_un_veto_suma_un_solo_intento(self):
        self.assertEqual(self.correr("polymarket"), 0)
        self.assertEqual({r["intentos"] for r in self.estado()["preguntas"].values()}, {2})  # le queda uno
        self.assertEqual(self.correr("polymarket"), 1)
        self.assertIn("se perdió", self.salida)
        self.correr("polymarket")
        self.assertEqual({r["intentos"] for r in self.estado()["preguntas"].values()}, {3})
        self.assertEqual(self.m.pronosticos, [])

    def una_sola(self):
        self.setUp()
        self.m.q = {i: q for i, q in self.m.q.items() if "cyclone" in json.dumps(q)}
        self.assertEqual(len(self.m.q), 1)

    def test_el_intento_de_mas_no_pasa_de_dos_topes(self):
        tope = CFG["tope_usd_por_pregunta"]
        casos = ((("polymarket",) * 4, 3, 0.36),               # descartes baratos: tiene el de más
                 (("cuotas_y_muere",) * 4, 2, 0.12 + tope),    # el segundo cobró, o eso se supone: no lo tiene
                 (("muere_siempre", "cuotas", "bien"), 2, 0.12 + tope),  # lo mismo si el descarte viene después
                 (("veto_caro",) * 4, 2, 3.06))                # pasarse por centavos no le saca el segundo
        for modos, llamadas, usd in casos:
            with self.subTest(modos):
                self.una_sola()
                salidas = [(self.correr(m), self.salida) for m in modos]
                self.assertEqual((len(self.llamadas()), self.m.pronosticos), (llamadas, []))
                self.assertAlmostEqual(self.estado()["gasto"][bot.mes()], usd)
                r = next(iter(self.estado()["preguntas"].values()))
                self.assertEqual((r["estado"], r["usd"]), ("perdida", round(usd, 4)))
                self.assertEqual([c for c, s in salidas if "se perdió" in s], [1])  # avisa una sola vez

    def test_el_borde_del_intento_de_mas(self):
        tope = CFG["tope_usd_por_pregunta"]
        for vedadas, usd, tiene in ((0, 0, 2), (1, 0.3, 3), (1, tope, 3), (1, tope + 0.01, 2), (2, 0.3, 3)):
            self.assertEqual(bot.intentos_que_tiene({"vedadas": vedadas, "usd": usd}, CFG), tiene, (vedadas, usd))

    def test_un_intento_cortado_cuenta_y_avisa(self):
        self.una_sola()
        for _ in range(2):
            self.correr("cuelga", matar=True)
        self.assertAlmostEqual(next(iter(self.estado()["preguntas"].values()))["usd"], 2 * CFG["tope_usd_por_pregunta"])
        self.assertEqual(self.correr(), 1)
        self.assertIn("se perdió", self.salida)
        self.assertEqual((self.correr(), len(self.llamadas())), (0, 2))
        self.assertNotIn("se perdió", self.salida)

    def test_el_reintento_por_veto_respeta_el_tope(self):
        self.poner_gasto(88.7)  # entran 88,70, 88,82 y 88,94
        self.assertEqual(self.correr("cuotas"), 1)
        self.assertIn("tope del mes", self.salida)
        self.assertLessEqual(self.estado()["gasto"][bot.mes()], 90)

    def test_que_frena_el_veto(self):
        q, sobre = EJEMPLOS[0], {**EJEMPLOS[0], "title": "Will Kalshi report more than 5% growth?"}
        for texto in ("Ver https://gamma-api.polymarket.com/x", "según kalshi.com/markets", "Kalshi traders price a cut at 62%.",
                      "Polymarket shows 0.62 for yes", "Polymarket: 41¢"):
            with self.assertRaises(bot.Vedado, msg=texto):
                bot.revisar_vetos(q, texto)
        for texto in ("I did not use Polymarket or Kalshi. The bookmaker odds imply 62%.", "Futures imply 62%.\nNo Kalshi figure was used."):
            bot.revisar_vetos(q, texto)
        bot.revisar_vetos(sobre, "Kalshi said volume grew 40%, per Reuters.")
        with self.assertRaises(bot.Vedado):
            bot.revisar_vetos(sobre, "Kalshi grew 40% (https://kalshi.com/news)")

    def test_tope_por_pregunta(self):
        self.assertEqual(self.correr("tope"), 0)
        self.assertEqual(self.correr("tope"), 1)
        self.correr("tope")
        self.assertEqual((len(self.llamadas()), self.m.pronosticos), (8, []))  # dos intentos por pregunta y basta
        a = self.llamadas()[0]["args"]
        self.assertEqual(a[a.index("--max-budget-usd") + 1], str(CFG["tope_usd_por_pregunta"]))

    def test_sin_credito_corta_y_despues_sigue(self):
        self.assertEqual(self.correr("sin_credito"), 1)
        self.assertEqual((len(self.llamadas()), self.estado()["gasto"][bot.mes()]), (1, 0))
        self.assertEqual(self.correr("muere"), 0)
        self.correr()
        self.assertEqual(len(self.m.pronosticos), 4)

    def test_una_pregunta_problematica_no_traba_la_cola(self):
        self.correr("envenenada"), self.correr("envenenada")
        self.assertEqual({p["question"] for p in self.m.pronosticos}, {2, 3, 4})

    def test_una_falla_que_cobra_no_se_repite_sin_fin(self):
        tope = CFG["tope_usd_por_pregunta"]
        for falso, costo in (("cobra", 0.5), ("muere_siempre", tope)):  # si no se sabe cuánto costó, cuenta el máximo
            with self.subTest(falso):
                self.una_sola()
                for _ in range(6):
                    self.correr(falso)
                self.assertEqual(len(self.llamadas()), CFG["max_intentos_por_pregunta"])
                self.assertAlmostEqual(self.estado()["gasto"][bot.mes()], costo * CFG["max_intentos_por_pregunta"])
                self.assertIn("perdida", self.estado()["avisos"])

    def test_una_ia_colgada_no_arrastra_a_las_demas(self):
        self.assertEqual(self.correr("cuelga", BOT_ESPERA="3"), 1)
        self.assertEqual(len(self.llamadas()), 1)
        self.correr()
        self.assertEqual(len(self.m.pronosticos), 4)

    def test_el_tope_dice_cuanto_es_supuesto(self):
        tope = CFG["tope_usd_por_pregunta"]
        self.m.q = {i: q for i, q in self.m.q.items() if "cyclone" in json.dumps(q)}
        self.poner_gasto(CFG["tope_usd_por_mes"] - tope)
        self.correr("muere_siempre")
        self.assertEqual(self.estado()["supuesto"][bot.mes()], tope)
        self.correr()
        self.assertIn(f"de los que {tope:.2f} son supuestos", self.salida)
        self.poner_gasto(CFG["tope_usd_por_mes"])
        self.correr()
        self.assertNotIn("supuestos", self.salida)

    def test_un_ensayo_no_manda_lo_pendiente_de_otro_torneo(self):
        self.m.falla.add("corta_antes")
        self.correr()
        self.m.falla.clear()
        e = self.estado()
        pendientes = [i for i, r in e["preguntas"].items() if r["estado"] == "listo"]
        self.assertEqual(len(pendientes), 4)
        for i in pendientes[:2]:
            e["preguntas"][i]["torneo"] = "33232"
        with open(os.path.join(self.t.name, "estado.json"), "w", encoding="utf-8") as f:
            json.dump(e, f)
        self.correr()
        self.assertEqual({str(p["question"]) for p in self.m.pronosticos}, set(pendientes[2:]))

    def test_perder_un_comentario_avisa(self):
        self.m.falla.add("comentario")
        for _ in range(6):
            self.correr()
        self.assertIn("comentario", self.estado()["avisos"])
        self.assertEqual(len(self.m.pronosticos), 4)

    def test_solo_una_falla_avisada_se_lo_dice_a_github(self):
        salida = os.path.join(self.t.name, "salida.txt")
        for falso, hay in (("sin_credito", True), ("bien", False)):
            with self.subTest(falso):
                open(salida, "w").close()
                self.correr(falso, GITHUB_OUTPUT=salida)
                with open(salida) as f:
                    self.assertEqual("aviso=si" in f.read(), hay)

    def test_la_llave_frena_los_torneos_tambien_a_mano(self):
        with open(os.path.join(AQUI, ".github", "workflows", "bot.yml"), encoding="utf-8") as f:
            regla = re.search(r"\njobs:\n  bot:\n(?: +#.*\n)*    if: (.+)\n", f.read()).group(1)
        for a, b in (("||", " or "), ("&&", " and "), ("inputs.modo", "modo"), ("inputs.origen", "origen"), ("vars.ENCENDIDO", "llave")):
            regla = regla.replace(a, b)
        for modo in ("ensayo", "torneos", "puntajes", "aviso"):
            for llave in ("", "no", "prueba", "si", "sí"):
                for origen in ("", "reloj"):
                    corre = bool(eval(regla, {"__builtins__": {}}, {"modo": modo, "llave": llave, "origen": origen}))
                    self.assertEqual(corre, modo != "torneos" or llave in ("si", "sí"), (modo, llave, origen))

    def test_la_cadena_del_reloj(self):
        """El paso de reloj.yml, tal cual, con un GitHub de mentira y sin esperar entre reintentos."""
        with open(os.path.join(AQUI, ".github", "workflows", "reloj.yml"), encoding="utf-8") as f:
            paso = re.search(r"\n        run: \|\n((?:          .*\n?|\n)+)", f.read()).group(1)
        bash = shutil.which("bash")
        if os.name == "nt":  # el primero de Windows puede ser el de WSL: va el que trae Git
            bash = os.path.join(subprocess.check_output(["git", "--exec-path"], text=True).strip(), "..", "..", "..", "bin", "bash.exe")
        falso = """sleep() { :; }
gh() {
  echo "$*" >> llamadas; n=$(wc -l < llamadas)
  bien() { if [ "$1" = api ]; then date -u -d "-${HACE:-29} minutes" +%Y-%m-%dT%H:%M:%SZ; fi; }
  case "$CASO $1" in
    "una "*) if [ "$n" = 1 ]; then echo '{"message":"x"}'; return 1; fi; bien "$1" ;;
    "siempre api") echo '{"message":"x"}'; return 1 ;;
    "vacia api") echo ;;
    "nula api") echo null ;;
    "lanzar workflow") if [ "$n" = 2 ]; then return 1; fi ;;
    *) bien "$1" ;;
  esac
}
"""
        pedidos = ["workflow run reloj.yml --ref main", "workflow run bot.yml --ref main -f modo=torneos -f origen=reloj"]
        for caso, hace, consultas, lanza in (("bien", 29, 1, pedidos), ("una", 29, 2, pedidos), ("lanzar", 29, 1, pedidos[:1] + pedidos),
                                             ("bien", 1, 1, []), ("una", 1, 2, []), ("siempre", 29, 10, []), ("vacia", 29, 10, []), ("nula", 29, 10, [])):
            with self.subTest(f"{caso}, {hace}"), tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
                with open(os.path.join(t, "paso.sh"), "w", encoding="utf-8", newline="\n") as f:
                    f.write(falso + re.sub("(?m)^ {10}", "", paso))
                r = subprocess.run([bash, "-e", "paso.sh"], cwd=t, capture_output=True, timeout=60, env={
                    **os.environ, "CASO": caso, "HACE": str(hace), "GH_REPO": "a/b", "GITHUB_RUN_ID": "7", "RAMA": "main"})
                with open(os.path.join(t, "llamadas"), encoding="utf-8") as f:
                    llamadas = f.read().splitlines()
                self.assertEqual((r.returncode, len([x for x in llamadas if x.startswith("api repos/a/b/actions/runs/7")]),
                                  [x for x in llamadas if x.startswith("workflow")]), (0 if lanza else 1, consultas, lanza), r.stdout + r.stderr)

    def test_las_claves_tienen_nombres_que_las_corridas_viejas_no_leen(self):
        with open(os.path.join(AQUI, ".github", "workflows", "bot.yml"), encoding="utf-8") as f:
            flujo = f.read()
        self.assertEqual(sorted(re.findall(r"(\w+): \$\{\{ secrets\.(\w+) \}\}", flujo)),
                         [("ANTHROPIC_API_KEY", "CLAVE_CLAUDE"), ("METACULUS_TOKEN", "CLAVE_METACULUS")])
        self.assertEqual(len(re.findall(r"\bsecrets\b", flujo)), 2)
        for nombre, secreto in (("METACULUS_TOKEN", "CLAVE_METACULUS"), ("ANTHROPIC_API_KEY", "CLAVE_CLAUDE")):
            self.assertEqual(self.correr(**{nombre: None}), 1)
            self.assertIn(f"el secreto {secreto})", self.salida)

    def test_el_agente_solo_puede_buscar_y_leer(self):
        self.correr()
        for llamada in self.llamadas():
            a = llamada["args"]
            for opcion in ("--tools", "--allowedTools"):
                self.assertEqual(a[a.index(opcion) + 1], "WebSearch,WebFetch")
            for opcion in ("--restricted", "--strict-mcp-config", "--disable-slash-commands"):
                self.assertIn(opcion, a)
            self.assertEqual(llamada["menciones"], "1")

    def test_respuesta_sin_pronostico(self):
        self.correr("basura")
        self.assertEqual((self.m.pronosticos, self.m.comentarios), ([], []))

    def test_metaculus_caido_no_gasta(self):
        self.m.falla.add("caido")
        self.assertEqual(self.correr(), 1)
        self.assertIn("Metaculus no contesta", self.salida)
        self.assertEqual(self.llamadas(), [])

    def test_se_corta_antes_de_guardar(self):
        self.m.falla.add("corta_antes")
        self.assertEqual(self.correr(), 1)
        self.m.falla.clear()
        self.correr()
        self.assertEqual((len(self.m.pronosticos), len(self.m.comentarios), len(self.llamadas())), (4, 4, 4))

    def test_se_corta_despues_de_guardar(self):
        self.m.falla.add("corta_despues")
        self.correr()
        self.m.falla.clear()
        self.correr()
        self.assertEqual((len(self.m.pronosticos), len(self.m.comentarios), len(self.llamadas())), (4, 4, 4))

    def test_falla_el_comentario(self):
        self.m.falla.add("comentario")
        self.correr()
        self.m.falla.clear()
        self.correr()
        self.assertEqual((len(self.m.pronosticos), len(self.m.comentarios), len(self.llamadas())), (4, 4, 4))

    def test_rechazo_no_insiste_para_siempre(self):
        self.m.falla.add("rechaza")
        for _ in range(5):
            self.correr()
        self.assertEqual({r["estado"] for r in self.estado()["preguntas"].values()}, {"rechazada"})
        self.assertFalse(any("envio" in r for r in self.estado()["preguntas"].values()))
        self.assertEqual(len(self.llamadas()), 4)

    def test_no_llega_al_cierre(self):
        for q in self.m.q.values():
            q["scheduled_close_time"] = "2020-01-01T00:00:00Z"
        self.assertEqual(self.correr(), 0)
        self.assertEqual(self.llamadas(), [])


class Formatos(unittest.TestCase):
    def test_distribuciones_al_azar(self):
        import random
        azar = random.Random(7)
        for _ in range(600):
            lo = azar.uniform(-50, 50)
            ancho = 10 ** azar.uniform(-1, 5)
            k = dict(min=lo, max=lo + ancho, cero=azar.choice([None, lo - ancho * azar.uniform(.001, 1)]),
                     n=azar.choice([200, 200, 60, 100]), abre_min=azar.random() < .5, abre_max=azar.random() < .5)
            c, s = azar.uniform(lo - .1 * ancho, lo + 1.1 * ancho), ancho * 10 ** azar.uniform(-4, 0)
            v = sorted(c + s * azar.gauss(0, 1) for _ in bot.PERCENTILES)
            try:
                F = bot.cdf_por_percentiles(dict(zip(map(str, bot.PERCENTILES), v)), k)
            except bot.Invalido as x:
                self.assertIn("fuera", str(x))
                continue
            bot.revisar_cdf(F, k)

    def test_mediana_en_su_lugar(self):
        k = dict(min=0, max=100, cero=None, n=200, abre_min=True, abre_max=True)
        F = bot.cdf_por_percentiles({str(p): 30 + p / 5 for p in bot.PERCENTILES}, k)
        self.assertAlmostEqual(F[80], 0.5, delta=0.01)  # la mediana es 40

    def test_respuestas_malas(self):
        b, n, d, o = EJEMPLOS
        buenos = {str(p): 4 + p / 100 for p in bot.PERCENTILES}
        for q, r in [(b, {"probability": 20}), (b, {"probability": "0.2"}), (b, {}), (b, {"probability": float("nan")}),
                     (o, {"options": {"Arsenal": 1}}), (o, {"options": {"Arsenal": 1, "Manchester City": 1, "Liverpool": 0, "Other": 0}}),
                     (n, {"percentiles": {**buenos, "50": 1}}), (n, {"percentiles": {"50": 4}}), (n, {}),
                     (n, {"percentiles": {p: v * 100 for p, v in buenos.items()}}), (d, {"values": {"0": 1}, "above": 0})]:
            with self.assertRaises(bot.Invalido, msg=str(r)):
                bot.armar_envio(q, r)

    def test_binaria_recorta(self):
        self.assertEqual(bot.armar_envio(EJEMPLOS[0], {"probability": 0.0})["probability_yes"], 0.01)


def real():
    m = Metaculus(EJEMPLOS[2:3])
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
        env = {**os.environ, "METACULUS_API": m.url, "METACULUS_TOKEN": "de-mentira", "BOT_SESION_DEL_PLAN": "1",
               "BOT_ESTADO": os.path.join(t, "estado.json")}
        env.pop("ANTHROPIC_API_KEY", None)
        for _ in range(2):
            subprocess.run([sys.executable, os.path.join(AQUI, "bot.py"), "correr", "--torneo", "x"], env=env)
    print(f"Metaculus de mentira recibió {len(m.pronosticos)} pronóstico y {len(m.comentarios)} comentario (se esperaba 1 y 1).")
    return 0 if len(m.pronosticos) == len(m.comentarios) == 1 else 1


if __name__ == "__main__":
    if "--real" in sys.argv:
        sys.exit(real())
    pruebas = [p for grupo in unittest.defaultTestLoader.loadTestsFromModule(sys.modules["__main__"]) for p in grupo]

    def una(p):
        r = unittest.TestResult()
        p.run(r)
        return p.id().split(".")[-1], r.errors + r.failures

    with concurrent.futures.ThreadPoolExecutor(5) as ex:
        malas = [(n, m[0][1]) for n, m in ex.map(una, pruebas) if m]
    for n, detalle in malas:
        print(f"FALLA {n}\n{detalle}")
    print(f"{len(pruebas) - len(malas)} de {len(pruebas)} pruebas bien.")
    sys.exit(1 if malas else 0)
