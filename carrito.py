#include <WiFi.h>
#include <ESPAsyncWebServer.h>
#include <AsyncTCP.h>
#include <Preferences.h> // Librería nativa para la memoria flash

// ================= CONFIGURACIÓN WI-FI =================
const char* ssid = "Carrito_Limpieza_ESP32"; 
const char* password = "robotica123";         

AsyncWebServer server(80);
AsyncWebSocket ws("/ws");
Preferences prefs; // Objeto para manejar la memoria

// ================= CONFIGURACION DE PINES =================
#define LEFT_IN1   12   
#define LEFT_IN2   14 
#define RIGHT_IN1  26 
#define RIGHT_IN2  27  

// ================= CONFIGURACION PWM ESP32 =================
#define PWM_FREQ       5000   
#define PWM_RESOLUTION 8      
#define MIN_VEL_REAL   130    // Piso mínimo físico para tus motores

// ================= VARIABLES GLOBALES DINÁMICAS =================
int MAX_VEL_LIMIT = 180;      // Se cargará automáticamente desde la memoria
int v_actual = 0;

// Variables para la rampa de aceleración SUAVE
int objetivoIzq = 0, actualIzq = 0;
int objetivoDer = 0, actualDer = 0;
unsigned long ultimoTiempoRampa = 0;

const int PASO_RAMPA = 8;         
const int INTERVALO_RAMPA = 20;   

// ================= PÁGINA WEB CON SELECTOR DE PERFILES =================
const char index_html[] PROGMEM = R"rawliteral(
<!DOCTYPE html>
<html>
<head>
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
    <meta charset="utf-8">
    <title>Joystick ESP32 Pro</title>
    <style>
        body { font-family: Arial, sans-serif; text-align: center; background-color: #1e1e24; color: white; margin: 0; padding: 0; user-select: none; overflow: hidden; }
        h1 { margin-top: 15px; font-size: 20px; color: #00adb5; margin-bottom: 5px; }
        .container { display: flex; flex-direction: column; align-items: center; justify-content: center; height: 80vh; }
        #joy_container { width: 200px; height: 200px; background-color: #222831; border-radius: 50%; position: relative; box-shadow: 0 10px 20px #000, inset 0 0 15px #111; display:flex; align-items:center; justify-content:center; }
        #stick { width: 65px; height: 65px; background-color: #00adb5; border-radius: 50%; position: absolute; box-shadow: 0 5px 10px rgba(0,0,0,0.5); touch-action: none; }
        
        .profile-container { margin-top: 15px; display: flex; gap: 15px; justify-content: center; width: 85%; max-width: 280px; }
        .btn-profile { flex: 1; padding: 12px; font-size: 14px; font-weight: bold; border: none; border-radius: 8px; color: white; cursor: pointer; background-color: #393e46; transition: 0.2s; box-shadow: 0 3px #222831; }
        .btn-profile:active { transform: translateY(2px); box-shadow: 0 1px #222831; }
        .active-medio { background-color: #00adb5 !important; }
        .active-rapido { background-color: #ee5253 !important; }

        .status-box { background-color: #222831; padding: 10px; border-radius: 10px; width: 80%; max-width: 280px; font-size: 14px; box-shadow: inset 0 0 10px #000; margin-top: 15px; }
        .status-box p { margin: 5px 0; }
    </style>
</head>
<body>
    <h1>CONTROL INTELIGENTE v7.1</h1>
    <div class="container">
        <div id="joy_container">
            <div id="stick"></div>
        </div>

        <div class="profile-container">
            <button id="btn-M" class="btn-profile" onclick="setPerfil('M')">Medio</button>
            <button id="btn-R" class="btn-profile" onclick="setPerfil('R')">Turbo</button>
        </div>

        <div class="status-box">
          <p>Potencia Actual: <span id="val-vel">0</span>/255</p>
          <p>Límite Guardado: <span id="val-lim">--</span>/255</p>
          <p>Conexión: <span id="ws-ind">desconocida</span></p>
        </div>
    </div>

    <script>
        var gateway = `ws://${window.location.hostname}/ws`;
        var websocket;
        
        window.addEventListener('load', () => { initWebSocket(); initJoystickLocal(); });

        function initWebSocket() {
            websocket = new WebSocket(gateway);
            websocket.onmessage = (e) => {
                var data = e.data.split(',');
                document.getElementById('val-vel').innerText = data[0];
                
                let limiteActual = parseInt(data[1]);
                document.getElementById('val-lim').innerText = limiteActual;
                
                // Actualizar visualmente la selección actual en la pantalla
                document.getElementById('btn-M').classList.toggle('active-medio', limiteActual <= 190);
                document.getElementById('btn-R').classList.toggle('active-rapido', limiteActual > 190);
            };
            document.getElementById('ws-ind').innerText = 'conectado';
            websocket.onopen = () => { document.getElementById('ws-ind').innerText = 'conectado'; };
            websocket.onclose = () => { document.getElementById('ws-ind').innerText = 'desconectado'; setTimeout(initWebSocket, 2000); };
        }

        function setPerfil(perfil) {
            if (websocket && websocket.readyState === WebSocket.OPEN) {
                websocket.send("P/" + perfil);
            }
        }

        function initJoystickLocal() {
            const base = document.getElementById('joy_container');
            const stick = document.getElementById('stick');
            let active = false, startX, startY;
            const maxDist = 65; 
            let lastSend = 0;

            function handleStart(e) {
                active = true;
                const touch = e.touches ? e.touches[0] : e;
                startX = touch.clientX;
                startY = touch.clientY;
            }

            function handleMove(e) {
                if (!active) return;
                const touch = e.touches ? e.touches[0] : e;
                let dx = touch.clientX - startX;
                let dy = touch.clientY - startY;
                let dist = Math.sqrt(dx*dx + dy*dy);

                if (dist > maxDist) {
                    dx = (dx / dist) * maxDist;
                    dy = (dy / dist) * maxDist;
                    dist = maxDist;
                }

                stick.style.transform = `translate(${dx}px, ${dy}px)`;

                let now = Date.now();
                if (now - lastSend > 50) {
                    lastSend = now;
                    let angle = Math.round(Math.atan2(-dy, dx) * 180 / Math.PI);
                    if (angle < 0) angle += 360;
                    let pct = Math.round((dist / maxDist) * 100);
                    
                    if (websocket && websocket.readyState === WebSocket.OPEN) {
                        websocket.send("J," + angle + "," + pct);
                    }
                }
            }

            function handleEnd() {
                if (!active) return;
                active = false;
                stick.style.transform = 'translate(0px, 0px)';
                if (websocket && websocket.readyState === WebSocket.OPEN) websocket.send("ST");
            }

            base.addEventListener('touchstart', handleStart);
            window.addEventListener('touchmove', handleMove, { passive: false });
            window.addEventListener('touchend', handleEnd);
            base.addEventListener('mousedown', handleStart);
            window.addEventListener('mousemove', handleMove);
            window.addEventListener('mouseup', handleEnd);
        }
        window.oncontextmenu = (e) => e.preventDefault();
    </script>
</body>
</html>
)rawliteral";

// ================= MANEJO DE WEBSOCKETS =================
void notifyClients() {
  String stateStr = String(v_actual) + "," + String(MAX_VEL_LIMIT);
  ws.textAll(stateStr);
}

void parseJoystick(String msg) {
  int firstComma = msg.indexOf(',');
  int secondComma = msg.indexOf(',', firstComma + 1);
  
  if (firstComma != -1 && secondComma != -1) {
    int angulo = msg.substring(firstComma + 1, secondComma).toInt();
    int distancia = msg.substring(secondComma + 1).toInt();
    
    int potenciaEfectiva = map(distancia, 0, 100, 0, MAX_VEL_LIMIT);
    
    if (potenciaEfectiva > 10 && potenciaEfectiva < MIN_VEL_REAL) {
      potenciaEfectiva = MIN_VEL_REAL;
    }
    
    v_actual = potenciaEfectiva;
    
    float rad = angulo * PI / 180.0;
    float x = -cos(rad) * potenciaEfectiva;
    float y = sin(rad) * potenciaEfectiva;
    
    if (angulo > 180 && angulo < 360) {
      x = -x; 
    }
    
    int izq = y - x;
    int der = y + x;
    
    objetivoIzq = constrain(izq, -MAX_VEL_LIMIT, MAX_VEL_LIMIT);
    objetivoDer = constrain(der, -MAX_VEL_LIMIT, MAX_VEL_LIMIT);
  }
}

void actualizarMotoresRampa() {
  unsigned long tiempoActual = millis();
  if (tiempoActual - ultimoTiempoRampa >= INTERVALO_RAMPA) {
    ultimoTiempoRampa = tiempoActual;
    
    if (actualIzq < objetivoIzq) {
      actualIzq = min(actualIzq + PASO_RAMPA, objetivoIzq);
    } else if (actualIzq > objetivoIzq) {
      actualIzq = max(actualIzq - PASO_RAMPA, objetivoIzq);
    }
    
    if (actualDer < objetivoDer) {
      actualDer = min(actualDer + PASO_RAMPA, objetivoDer);
    } else if (actualDer > objetivoDer) {
      actualDer = max(actualDer - PASO_RAMPA, objetivoDer);
    }
    
    int left_in1 = (actualIzq > 0) ? actualIzq : 0;
    int left_in2 = (actualIzq < 0) ? -actualIzq : 0;
    int right_in1 = (actualDer > 0) ? actualDer : 0;
    int right_in2 = (actualDer < 0) ? -actualDer : 0;
    
    ledcWrite(LEFT_IN1, left_in1);
    ledcWrite(LEFT_IN2, left_in2);
    ledcWrite(RIGHT_IN1, right_in1);
    ledcWrite(RIGHT_IN2, right_in2);
  }
}

void handleWebSocketMessage(void *arg, uint8_t *data, size_t len) {
  AwsFrameInfo *info = (AwsFrameInfo*)arg;
  if (info->final && info->index == 0 && info->len == len && info->opcode == WS_TEXT) {
    data[len] = '\0';
    String msg = String((char*)data);
    
    if (msg == "ST") {
      objetivoIzq = 0;
      objetivoDer = 0;
      v_actual = 0;
    } 
    else if (msg.startsWith("J")) {
      parseJoystick(msg);
    }
    // Procesar solo los dos perfiles válidos
    else if (msg.startsWith("P/")) {
      char perfil = msg.charAt(2);
      
      prefs.begin("car-config", false); 
      if (perfil == 'M') {
        MAX_VEL_LIMIT = 180; // Modo Limpieza (Fluido)
      } else if (perfil == 'R') {
        MAX_VEL_LIMIT = 230; // Modo Turbo (Fuerza máxima)
      }
      prefs.putInt("max_v", MAX_VEL_LIMIT); 
      prefs.end(); 
      
      Serial.print("Nuevo límite de velocidad guardado: ");
      Serial.println(MAX_VEL_LIMIT);
    }
    notifyClients();
  }
}

void onEvent(AsyncWebSocket *server, AsyncWebSocketClient *client, AwsEventType type,
             void *arg, uint8_t *data, size_t len) {
  if (type == WS_EVT_DATA) {
    handleWebSocketMessage(arg, data, len);
  }
}

// ================= SETUP =================
void setup() {
  Serial.begin(115200);
  delay(500);
  
  // Cargar configuración guardada
  prefs.begin("car-config", true);
  MAX_VEL_LIMIT = prefs.getInt("max_v", 180); // Si está vacío, inicia en modo Medio (180)
  prefs.end();
  
  Serial.print("Velocidad máxima cargada: ");
  Serial.println(MAX_VEL_LIMIT);
  
  pinMode(LEFT_IN1, OUTPUT); pinMode(LEFT_IN2, OUTPUT);
  pinMode(RIGHT_IN1, OUTPUT); pinMode(RIGHT_IN2, OUTPUT);
  
  ledcAttach(LEFT_IN1, PWM_FREQ, PWM_RESOLUTION);
  ledcAttach(LEFT_IN2, PWM_FREQ, PWM_RESOLUTION);
  ledcAttach(RIGHT_IN1, PWM_FREQ, PWM_RESOLUTION);
  ledcAttach(RIGHT_IN2, PWM_FREQ, PWM_RESOLUTION);
  
  ledcWrite(LEFT_IN1, 0); ledcWrite(LEFT_IN2, 0);
  ledcWrite(RIGHT_IN1, 0); ledcWrite(RIGHT_IN2, 0);

  Serial.print("Configurando Wi-Fi Local...");
  WiFi.softAP(ssid, password);
  Serial.println(" ¡Listo!");

  ws.onEvent(onEvent);
  server.addHandler(&ws);

  server.on("/", HTTP_GET, [](AsyncWebServerRequest *request){
    request->send_P(200, "text/html", index_html);
  }); 

  server.begin();
}

// ================= LOOP PRINCIPAL =================
void loop() {
  ws.cleanupClients(); 
  actualizarMotoresRampa();
  delay(1);
}