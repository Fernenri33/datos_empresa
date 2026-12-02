import csv
import json
import os
import threading
import tkinter as tk
from tkinter import filedialog, messagebox
import webbrowser

import ollama
from PIL import Image, ImageTk

# --- CONFIGURACIÓN DE MODELO ---
MODELO_OLLAMA = "gemma3:1b"

# --- VENTANA PRINCIPAL ---
ventana = tk.Tk()
ventana.title("Sistema de Inteligencia de Negocios & Dashboard IA")
ventana.geometry("760x680")
ventana.config(bg="#1e1e2f")

# Variables globales de datos
datos_cargados = {"registros": [], "metricas": {}, "analisis_ia": "", "ruta_html": ""}

# --- ESTILOS VISUALES ---
COLOR_BG = "#1e1e2f"
COLOR_CARD = "#27293d"
COLOR_TEXT = "#ffffff"
COLOR_MUTED = "#9a9a9a"

# --- ENCABEZADO ---
header_frame = tk.Frame(ventana, bg=COLOR_BG)
header_frame.pack(fill=tk.X, padx=20, pady=(15, 5))

lbl_titulo = tk.Label(
    header_frame,
    text="Analizador Empresarial con IA",
    font=("Segoe UI", 16, "bold"),
    fg=COLOR_TEXT,
    bg=COLOR_BG,
)
lbl_titulo.pack(anchor="w")

lbl_archivo = tk.Label(
    header_frame,
    text="Ningún archivo cargado (Soporta .csv y .json sin librerías externas)",
    font=("Segoe UI", 9),
    fg=COLOR_MUTED,
    bg=COLOR_BG,
)
lbl_archivo.pack(anchor="w", pady=(2, 0))

# --- ÁREA DE TEXTO / LOG / REPORTE DE IA ---
chat_box = tk.Text(
    ventana,
    wrap="word",
    font=("Consolas", 10),
    bg=COLOR_CARD,
    fg="#00f2c3",
    insertbackground="white",
    relief=tk.FLAT,
    padx=12,
    pady=12,
)
chat_box.pack(fill=tk.BOTH, expand=True, padx=20, pady=10)

lbl_estado = tk.Label(
    ventana,
    text="Listo para cargar datos.",
    font=("Segoe UI", 9, "italic"),
    fg=COLOR_MUTED,
    bg=COLOR_BG,
)
lbl_estado.pack(anchor="w", padx=20)


# --- PROCESAMIENTO NATIVO (SIN PANDAS) ---
def limpiar_numero(val):
    """Convierte cadenas con símbolos de moneda o texto a float seguro."""
    if isinstance(val, (int, float)):
        return float(val)
    if not val:
        return 0.0
    val_str = str(val).replace("$", "").replace(",", "").strip()
    try:
        return float(val_str)
    except ValueError:
        return 0.0


def procesar_metricas_nativas(filas: list) -> dict:
    """Calcula totales, márgenes y ventas por mes usando solo listas y diccionarios de Python."""
    if not filas:
        return {}

    # Mapeo de columnas insensibles a mayúsculas
    muestra = filas[0]
    keys_lower = {k.lower(): k for k in muestra.keys()}

    col_venta = next((keys_lower[k] for k in keys_lower if any(x in k for x in ["venta", "total", "precio", "monto", "ingreso"])), None)
    col_costo = next((keys_lower[k] for k in keys_lower if any(x in k for x in ["costo", "compra", "gasto"])), None)
    col_fecha = next((keys_lower[k] for k in keys_lower if any(x in k for x in ["fecha", "date", "mes"])), None)
    col_prod = next((keys_lower[k] for k in keys_lower if any(x in k for x in ["producto", "articulo", "item", "categoria"])), None)

    total_ventas = 0.0
    total_costos = 0.0
    ventas_mes = {}
    ventas_prod = {}

    for fila in filas:
        v = limpiar_numero(fila.get(col_venta, 0)) if col_venta else 0.0
        c = limpiar_numero(fila.get(col_costo, 0)) if col_costo else 0.0
        total_ventas += v
        total_costos += c

        # Agrupar por mes (asumiendo formato YYYY-MM o extrayendo primeros 7 caracteres)
        if col_fecha and fila.get(col_fecha):
            fecha_str = str(fila[col_fecha]).strip()
            mes = fecha_str[:7] if len(fecha_str) >= 7 else fecha_str
            ventas_mes[mes] = ventas_mes.get(mes, 0.0) + v

        # Agrupar por producto/categoría
        if col_prod and fila.get(col_prod):
            prod = str(fila[col_prod]).strip()
            ventas_prod[prod] = ventas_prod.get(prod, 0.0) + v

    utilidad = total_ventas - total_costos
    margen_pct = (utilidad / total_ventas * 100) if total_ventas > 0 else 0.0

    # Ordenar meses cronológicamente y top 5 productos
    ventas_mes_ordenado = dict(sorted(ventas_mes.items()))
    top_productos = dict(sorted(ventas_prod.items(), key=lambda item: item[1], reverse=True)[:5])

    return {
        "total_registros": len(filas),
        "total_ventas": round(total_ventas, 2),
        "total_costos": round(total_costos, 2),
        "utilidad_neta": round(utilidad, 2),
        "margen_porcentaje": round(margen_pct, 2),
        "ventas_por_mes": {k: round(v, 2) for k, v in ventas_mes_ordenado.items()},
        "top_productos": {k: round(v, 2) for k, v in top_productos.items()},
    }


# --- CARGA DE ARCHIVO NATIVO ---
def cargar_archivo():
    ruta = filedialog.askopenfilename(
        title="Seleccionar archivo de datos",
        filetypes=[
            ("Archivos de Datos", "*.csv;*.json"),
            ("Archivos CSV", "*.csv"),
            ("Archivos JSON", "*.json"),
        ],
    )
    if not ruta:
        return

    try:
        registros = []
        if ruta.lower().endswith(".csv"):
            with open(ruta, mode="r", encoding="utf-8-sig") as f:
                lector = csv.DictReader(f)
                registros = [fila for fila in lector]
        elif ruta.lower().endswith(".json"):
            with open(ruta, mode="r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list):
                    registros = data
                elif isinstance(data, dict):
                    # Por si viene estructurado como {"ventas": [...]}
                    for k in data:
                        if isinstance(data[k], list):
                            registros = data[k]
                            break
                    if not registros:
                        registros = [data]

        if not registros:
            messagebox.showwarning("Aviso", "El archivo está vacío o no contiene registros válidos.")
            return

        datos_cargados["registros"] = registros
        datos_cargados["metricas"] = procesar_metricas_nativas(registros)

        lbl_archivo.config(
            text=f"Archivo cargado: {os.path.basename(ruta)} ({len(registros)} registros)",
            fg="#00f2c3",
        )
        chat_box.delete("1.0", tk.END)
        chat_box.insert(
            tk.END,
            f"=== DATOS CARGADOS CON ÉXITO ===\n"
            f"• Registros leídos: {datos_cargados['metricas']['total_registros']}\n"
            f"• Ventas Totales: ${datos_cargados['metricas']['total_ventas']:,.2f}\n"
            f"• Costos/Compras: ${datos_cargados['metricas']['total_costos']:,.2f}\n"
            f"• Utilidad Neta: ${datos_cargados['metricas']['utilidad_neta']:,.2f} ({datos_cargados['metricas']['margen_porcentaje']}%)\n\n"
            f"Haz clic en '2. Analizar con IA' para ejecutar {MODELO_OLLAMA}.\n",
        )
        btn_analizar.config(state=tk.NORMAL)
    except Exception as e:
        messagebox.showerror("Error al leer archivo", f"No se pudo procesar el archivo:\n{e}")


# --- CONSULTA A OLLAMA ---
def analizar_con_ia():
    if not datos_cargados["registros"]:
        messagebox.showwarning("Atención", "Primero carga un archivo CSV o JSON.")
        return

    def tarea():
        btn_analizar.config(state=tk.DISABLED)
        btn_cargar.config(state=tk.DISABLED)
        lbl_estado.config(text=f"Consultando a {MODELO_OLLAMA} localmente...")
        chat_box.insert(tk.END, f"\n[{MODELO_OLLAMA}] Procesando diagnóstico estadístico...\n")
        chat_box.see(tk.END)

        m = datos_cargados["metricas"]
        prompt = f"""
Actúa como un Consultor Senior en Business Intelligence y Análisis Estadístico.
Analiza este resumen financiero de la empresa y genera un informe estructurado:

Resumen Financiero:
- Registros evaluados: {m['total_registros']}
- Total de Ventas: ${m['total_ventas']:,.2f}
- Costos / Compras Totales: ${m['total_costos']:,.2f}
- Utilidad Neta: ${m['utilidad_neta']:,.2f}
- Margen de Ganancia: {m['margen_porcentaje']}%
- Comportamiento mensual: {json.dumps(m['ventas_por_mes'], ensure_ascii=False)}
- Principales productos/categorías: {json.dumps(m['top_productos'], ensure_ascii=False)}

Estructura tu respuesta en texto con los siguientes puntos:
1. DIAGNÓSTICO FINANCIERO Y SALUD DEL MARGEN
2. TENDENCIAS TEMPORALES Y MESES DESTACADOS
3. DESEMPEÑO DE PRODUCTOS / CATEGORÍAS
4. RECOMENDACIONES ESTRATÉGICAS ACCIONABLES

Sé directo, profesional y analítico.
"""
        try:
            respuesta = ollama.chat(
                model=MODELO_OLLAMA,
                messages=[{"role": "user", "content": prompt}],
            )
            contenido = respuesta["message"]["content"]
            datos_cargados["analisis_ia"] = contenido

            chat_box.delete("1.0", tk.END)
            chat_box.insert(tk.END, f"=== REPORTE DE ANÁLISIS ESTADÍSTICO ({MODELO_OLLAMA}) ===\n\n")
            chat_box.insert(tk.END, contenido)
            chat_box.see(tk.END)

            lbl_estado.config(text="Análisis completado exitosamente.")
            btn_dashboard.config(state=tk.NORMAL)
        except Exception as err:
            messagebox.showerror("Error Ollama", f"No se pudo conectar con Ollama:\n{err}")
            lbl_estado.config(text="Error durante la consulta a Ollama.")
        finally:
            btn_analizar.config(state=tk.NORMAL)
            btn_cargar.config(state=tk.NORMAL)

    threading.Thread(target=tarea, daemon=True).start()


# --- DASHBOARD & REPORTE HTML ---
def generar_dashboard_html():
    if not datos_cargados["analisis_ia"]:
        messagebox.showwarning("Aviso", "Ejecuta primero el análisis con IA.")
        return

    m = datos_cargados["metricas"]
    analisis_texto = datos_cargados["analisis_ia"].replace("\n", "<br>")

    meses_labels = list(m["ventas_por_mes"].keys()) if m["ventas_por_mes"] else ["Periodo Único"]
    meses_valores = list(m["ventas_por_mes"].values()) if m["ventas_por_mes"] else [m["total_ventas"]]

    html_content = f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8">
  <title>Dashboard & Reporte Ejecutivo de IA</title>
  <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
  <style>
    * {{ box-sizing: border-box; margin: 0; padding: 0; font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; }}
    body {{ background: #0f172a; color: #f8fafc; padding: 30px; }}
    .container {{ max-width: 1200px; margin: 0 auto; }}
    .header {{ margin-bottom: 25px; border-bottom: 1px solid #334155; padding-bottom: 15px; display: flex; justify-content: space-between; align-items: center; }}
    .header h1 {{ font-size: 26px; color: #38bdf8; }}
    .badge {{ background: #0284c7; color: white; padding: 6px 14px; border-radius: 20px; font-size: 13px; font-weight: bold; }}
    
    .kpi-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 15px; margin-bottom: 30px; }}
    .kpi-card {{ background: #1e293b; padding: 20px; border-radius: 10px; border: 1px solid #334155; }}
    .kpi-card h4 {{ color: #94a3b8; font-size: 13px; text-transform: uppercase; margin-bottom: 8px; }}
    .kpi-card p {{ font-size: 24px; font-weight: bold; color: #ffffff; }}
    .kpi-card .positive {{ color: #4ade80; }}

    .charts-grid {{ display: grid; grid-template-columns: 2fr 1fr; gap: 20px; margin-bottom: 30px; }}
    .chart-container {{ background: #1e293b; padding: 20px; border-radius: 10px; border: 1px solid #334155; }}
    .chart-container h3 {{ color: #f1f5f9; font-size: 16px; margin-bottom: 15px; }}

    .ia-section {{ background: #1e293b; border-radius: 10px; padding: 25px; border-left: 5px solid #38bdf8; margin-bottom: 30px; }}
    .ia-section h2 {{ font-size: 18px; color: #38bdf8; margin-bottom: 15px; }}
    .ia-content {{ line-height: 1.7; font-size: 14.5px; color: #cbd5e1; }}
    
    .footer {{ text-align: center; color: #64748b; font-size: 12px; margin-top: 20px; }}
  </style>
</head>
<body>
  <div class="container">
    <div class="header">
      <div>
        <h1>Reporte Ejecutivo & Dashboard Empresarial</h1>
        <p style="color: #94a3b8; font-size: 13px; margin-top: 4px;">Generado automáticamente con análisis local de {MODELO_OLLAMA}</p>
      </div>
      <span class="badge">IA Status: Completado</span>
    </div>

    <div class="kpi-grid">
      <div class="kpi-card">
        <h4>Ventas Totales</h4>
        <p>${m['total_ventas']:,.2f}</p>
      </div>
      <div class="kpi-card">
        <h4>Costos / Compras</h4>
        <p>${m['total_costos']:,.2f}</p>
      </div>
      <div class="kpi-card">
        <h4>Utilidad Neta</h4>
        <p class="positive">${m['utilidad_neta']:,.2f}</p>
      </div>
      <div class="kpi-card">
        <h4>Margen</h4>
        <p class="positive">{m['margen_porcentaje']}%</p>
      </div>
    </div>

    <div class="charts-grid">
      <div class="chart-container">
        <h3>Evolución de Ventas por Mes</h3>
        <canvas id="ventasChart" height="130"></canvas>
      </div>
      <div class="chart-container">
        <h3>Distribución Ventas vs Costos</h3>
        <canvas id="costosVentasChart" height="130"></canvas>
      </div>
    </div>

    <div class="ia-section">
      <h2>Diagnóstico y Análisis Estadístico por IA</h2>
      <div class="ia-content">
        {analisis_texto}
      </div>
    </div>

    <div class="footer">
      Proyecto de Avance de Inteligencia Artificial • Equipo de Desarrollo
    </div>
  </div>

  <script>
    new Chart(document.getElementById('ventasChart'), {{
      type: 'bar',
      data: {{
        labels: {json.dumps(meses_labels)},
        datasets: [{{
          label: 'Ventas ($)',
          data: {json.dumps(meses_valores)},
          backgroundColor: '#38bdf8',
          borderRadius: 6
        }}]
      }},
      options: {{
        responsive: true,
        plugins: {{ legend: {{ labels: {{ color: '#cbd5e1' }} }} }},
        scales: {{
          x: {{ ticks: {{ color: '#94a3b8' }}, grid: {{ color: '#334155' }} }},
          y: {{ ticks: {{ color: '#94a3b8' }}, grid: {{ color: '#334155' }} }}
        }}
      }}
    }});

    new Chart(document.getElementById('costosVentasChart'), {{
      type: 'doughnut',
      data: {{
        labels: ['Utilidad Neta', 'Costos / Compras'],
        datasets: [{{
          data: [{max(0, m['utilidad_neta'])}, {m['total_costos']}],
          backgroundColor: ['#4ade80', '#f43f5e'],
          borderWidth: 0
        }}]
      }},
      options: {{
        responsive: true,
        plugins: {{ legend: {{ labels: {{ color: '#cbd5e1' }} }} }}
      }}
    }});
  </script>
</body>
</html>
"""
    ruta_salida = os.path.abspath("reporte_dashboard.html")
    with open(ruta_salida, "w", encoding="utf-8") as f:
        f.write(html_content)

    datos_cargados["ruta_html"] = ruta_salida
    messagebox.showinfo("Listo", f"Reporte generado con éxito:\n{ruta_salida}")
    webbrowser.open(f"file://{ruta_salida}")


# --- INTEGRANTES ---
def ver_integrantes():
    secundaria = tk.Toplevel(ventana)
    secundaria.title("Equipo de Desarrollo")
    secundaria.geometry("400x520")
    secundaria.config(bg="#f4f4f4")

    tk.Label(
        secundaria,
        text="Integrantes del Proyecto",
        font=("Arial", 13, "bold"),
        bg="#f4f4f4",
    ).pack(pady=12)

    nombres = (
        "• Harold Alexander Orellana González\n"
        "• Walter Gabriel Hernandez Hernandez\n"
        "• Fernando Enrique Portillo Palacios\n"
        "• Irvin Geovanny Ramirez Leiva"
    )
    tk.Label(secundaria, text=nombres, font=("Arial", 10), justify=tk.LEFT, bg="#f4f4f4").pack(pady=5)

    try:
        imagen = Image.open("equipo.jpg")
        imagen = imagen.resize((240, 240), Image.Resampling.LANCZOS)
        foto_render = ImageTk.PhotoImage(imagen)

        label_img = tk.Label(secundaria, image=foto_render, bg="#f4f4f4")
        label_img.image = foto_render
        label_img.pack(pady=15)
    except FileNotFoundError:
        tk.Label(
            secundaria,
            text="(No se encontró 'equipo.jpg' en la carpeta del proyecto)",
            fg="gray",
            bg="#f4f4f4",
        ).pack(pady=20)


# --- BOTONES DE CONTROL ---
panel_botones = tk.Frame(ventana, bg=COLOR_BG)
panel_botones.pack(pady=15)

btn_cargar = tk.Button(
    panel_botones,
    text="1. Cargar CSV/JSON",
    font=("Segoe UI", 9, "bold"),
    bg="#2c3e50",
    fg="white",
    padx=10,
    pady=6,
    command=cargar_archivo,
)
btn_cargar.pack(side=tk.LEFT, padx=6)

btn_analizar = tk.Button(
    panel_botones,
    text="2. Analizar con IA",
    font=("Segoe UI", 9, "bold"),
    bg="#8e44ad",
    fg="white",
    padx=10,
    pady=6,
    state=tk.DISABLED,
    command=analizar_con_ia,
)
btn_analizar.pack(side=tk.LEFT, padx=6)

btn_dashboard = tk.Button(
    panel_botones,
    text="3. Ver Dashboard HTML",
    font=("Segoe UI", 9, "bold"),
    bg="#27ae60",
    fg="white",
    padx=10,
    pady=6,
    state=tk.DISABLED,
    command=generar_dashboard_html,
)
btn_dashboard.pack(side=tk.LEFT, padx=6)

btn_equipo = tk.Button(
    panel_botones,
    text="Integrantes",
    font=("Segoe UI", 9),
    bg="#7f8c8d",
    fg="white",
    padx=10,
    pady=6,
    command=ver_integrantes,
)
btn_equipo.pack(side=tk.LEFT, padx=6)

ventana.mainloop()