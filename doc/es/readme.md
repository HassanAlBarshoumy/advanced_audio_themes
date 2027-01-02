# Temas de Audio Avanzados (Advanced Audio Themes)

Este complemento proporciona una experiencia de audio inmersiva para los usuarios del lector de pantalla NVDA mediante la reproducción de sonidos para diversos eventos de la interfaz de usuario. Permite la creación, instalación y personalización de temas de audio, mejorando la retroalimentación auditiva de la interfaz.

## Características

- **Efectos de audio:** Reproduce sonidos para eventos de la interfaz, como enfocar controles, navegar por listas y más.
- **Audio 3D:** Utiliza Steam Audio para proporcionar audio posicional 3D, ofreciendo una sensación de la ubicación de los controles en la pantalla.
- **DSP de audio avanzado:** Procesamiento de audio en tiempo real que incluye aumento de graves (Bass Boost), puerta de ruido (Noise Gate), recorte de silencios, normalización inteligente de volumen y envolventes suaves.
- **Atenuación de audio (Ducking):** Reduce automáticamente el volumen del tema de audio cuando NVDA habla para garantizar la claridad de la voz.
- **Reverberación:** Añade efectos de reverberación al audio para una experiencia más inmersiva.
- **Temas personalizables:** Permite a los usuarios crear, instalar y cambiar entre diferentes temas de audio.
- **Audio Themes Studio V2:** Una herramienta integrada para crear nuevos temas de audio o editar los existentes directamente desde el micrófono o arrastrando y soltando archivos.
- **Formatos de audio extendidos:** Soporte integrado de FFmpeg para MP3, FLAC, OGG, M4A y más.
- **Sonidos de escritura avanzados:** Simula la escritura en un teclado físico con posicionamiento de audio espacial, ajustes dinámicos de volumen según la velocidad y asignación inteligente de teclas especiales (Intro, Retroceso, Espacio, Mayús, Ctrl, Alt).
- **Escritura contextual:** Opción para restringir los sonidos de escritura solo a campos de texto editables.
- **Barras de progreso inteligentes:** Cambio de tono dinámico para las barras de progreso (tono más agudo = mayor porcentaje).
- **Detección del primer/último elemento:** Reproduce un sonido de "tope" específico al llegar al límite de una lista o menú.
- **Baliza / Sonar de audio:** Suelta una baliza de audio espacial en cualquier ubicación de la pantalla y navega alrededor para escuchar ecos de sonar en tiempo real que te guían en relación con la baliza.
- **Navegación avanzada:** Motores SentenceNav y BrowserNav integrados para una navegación fluida por texto y web sin conflictos con las teclas de flecha.
- **Capa de navegación:** Pulsa NVDA+Win+N para entrar en un modo de navegación rápida donde las flechas se mueven por frases, párrafos u otros elementos sin mantener presionados los modificadores.
- **Tienda de temas en la nube:** Descarga, previsualiza e instala temas creados por la comunidad directamente desde el Audio Themes Studio.
- **Perfiles específicos de aplicaciones:** Cambia automáticamente a un tema de audio y paquete de sonidos de escritura específicos según la aplicación activa.

- **Sonidos del Estado del Sistema (System Status Sounds):** Reproduce señales de audio para eventos a nivel del sistema, como cambios en la energía de CA, estado de la batería, conexión de dispositivos USB y conectividad de red.
- **Mejora de Emoji:** Motor de procesamiento de emojis que mejora la pronunciación y el manejo de emojis en toda la interfaz.
- **Anuncios del Portapapeles:** Reproduce señales de audio cuando se copia, corta o pega contenido en el portapapeles.

## Desarrollo y Créditos

El desarrollo y la consolidación de este complemento comenzaron a principios de mayo (específicamente el 3 de mayo de 2026) exclusivamente por **Hassan AlBarshoumy**.

Toda la refactorización del código, consolidaciones estructurales e integraciones de la interfaz gráfica (incluido el Audio Themes Studio V2 y los diálogos de configuración unificados) se realizaron para garantizar la máxima estabilidad y compatibilidad con NVDA 2026.1+.

**Desarrollador Principal y Consolidador:**
* Hassan AlBarshoumy

**Créditos y Agradecimientos:**
Este complemento se ha beneficiado enormemente de la fusión y el desarrollo de proyectos de código abierto anteriores en la comunidad de NVDA. Un agradecimiento especial a los desarrolladores originales:
* **Ahmed Sami:** Desarrollador original del complemento navSounds (Navigation Sound Effects) y por sus contribuciones.
* **Musharraf Omer:** Desarrollador original del complemento Audio Themes 3D.
* **Tony Malykh:** Desarrollador original de los complementos Earcons and Speech Rules, BrowserNav, SentenceNav y TextNav.
* **Austin Hicks & Bryan Smart:** Desarrolladores originales del complemento Unspoken.

**Contacto y Actualizaciones:** [https://t.me/HassanAlBarshoumy](https://t.me/HassanAlBarshoumy)

## Instalación

1. Descargue la última versión del complemento desde el canal oficial de Hassan.
2. Abra el archivo `.nvda-addon` descargado.
3. NVDA le pedirá que confirme la instalación. Elija "Sí".
4. Reinicie NVDA para completar la instalación.

## Cómo usar

### Activar/Desactivar Temas de Audio

Puede activar o desactivar la función de temas de audio en la configuración de NVDA:

1. Abra el menú de NVDA (NVDA+N).
2. Vaya a "Preferencias" -> "Opciones".
3. En el cuadro de diálogo de opciones, seleccione la categoría "Temas de Audio".
4. Marque o desmarque la casilla "Activar temas de audio".

### Selección y gestión de temas

- **Acerca de un tema:** Haga clic en el botón "Acerca de" para ver información sobre el tema seleccionado.

### Descripción general de las pestañas de configuración

El panel de configuración de Temas de Audio Avanzados contiene varias pestañas para personalizar cada aspecto de la experiencia de audio. A continuación, se detalla cada opción disponible:

#### La pestaña Básico: la primera pestaña

Esta es la pestaña con la que se abre el diálogo de configuración. Contiene las ocho opciones que hacen falta en el día a día, y nada más; las otras trece pestañas siguen igual y guardan todo lo demás. Cada opción lleva una línea que dice lo que va a oír, y las opciones están agrupadas por cuándo las oye, no por el nombre de la función que hay detrás.

- **El sonido en conjunto**
  - **Activar temas de audio:** sin la marca, el complemento se calla y NVDA habla solo con su propia voz.
  - **Seleccionar tema:** el conjunto de sonidos que da a cada elemento su propia voz.
  - **Volumen de los temas de audio:** lo fuerte que suenan los sonidos del complemento, aparte del habla; no hace nada mientras los sonidos siguen el volumen del habla.
- **Lo que oye al moverse**
  - **Reproducir un sonido para cada rol dentro de documentos y páginas web:** un sonido distinto para cada elemento: botón, enlace, casilla de verificación, encabezado.
  - **Reproducir sonidos del tema al navegar con las flechas:** un tono corto con cada línea por la que se mueve con las flechas.
  - **Reproducir sonidos del tema al pasar el ratón por encima:** un tono cuando el ratón se posa sobre un elemento, en lugar de leer su nombre.
- **Lo que oye al leer y escribir**
  - **Verbalizar roles al leer todo:** los sonidos del tema siguen sonando mientras NVDA lee una página de principio a fin.
  - **Activar sonidos de escritura:** un clic suave con cada letra, y un tono distinto para Espacio e Intro.

En la parte superior de la pestaña hay una línea: «Ocho opciones, con una línea sobre lo que va a oír. Todo lo demás está en las pestañas siguientes.»

La página no añade ninguna opción propia: cada opción de aquí es la misma que la de su pestaña avanzada, con la misma clave de configuración, el mismo valor predeterminado y el mismo comportamiento. Cambiar un valor aquí lo cambia allí, y la pestaña avanzada muestra lo que fijó la página básica.

Al final de la página hay un botón **Guía de configuración sencilla**, y debajo una línea que dice que la guía hace una pregunta sobre cada una de estas ocho opciones y las ajusta según responde.

##### La guía de configuración sencilla

La guía es un diálogo propio, y su título es el nombre del botón. Le pregunta por las ocho opciones una a una, en el orden en que las muestra la pestaña Básico, y con palabras sobre el sonido que va a oír, no sobre el nombre de la opción. Cada respuesta se aplica en el momento en que la elige, y oye el sonido que produce esa respuesta, así que juzga de oído y no por una descripción.

Cómo se abre:

1. Desde el botón **Guía de configuración sencilla**, al final de la pestaña Básico.
2. Por sí sola, una vez, en el primer arranque después de instalar el complemento, y nunca más por su cuenta. Que se abrió queda guardado en la configuración base de NVDA, así que cambiar de perfil no la trae de vuelta.

Cuántas preguntas hace:

- Ocho, una por cada opción. La pregunta del tema se salta cuando hay un solo tema instalado, así que la guía hace siete.
- Si responde No a «¿Quiere que el complemento haga sonidos junto a NVDA?», la guía termina en esa pregunta y pasa directo al resumen.

Cómo se mueve por ella:

- El primer paso es una bienvenida que dice cuántas preguntas hay; pulse **Empezar**.
- Cada pregunta es un grupo de opciones, y la pregunta es la etiqueta del grupo, así que NVDA la lee al llegar el foco al grupo. Las flechas Arriba y Abajo se mueven entre las respuestas, y elegir una la aplica al instante.
- **Siguiente** es el botón predeterminado del diálogo, así que Intro avanza desde cualquier sitio. **Atrás** vuelve a cualquier pregunta anterior con la respuesta que dio todavía elegida.
- En el último paso, **Listo** guarda y cierra, y **Abrir configuración** guarda, cierra y abre el diálogo de configuración del complemento.

Cómo se cancela y se devuelve todo:

- Escape, el botón **Cancelar** o cerrar la ventana devuelven los ocho valores a como estaban al abrir la guía, y lo dicen. No se guarda nada hasta pulsar **Listo** o **Abrir configuración**.

Qué dice el resumen:

- Una línea por cada una de las ocho opciones: su nombre corto y el valor en vigor. Después, una línea que dice que estas son las ocho opciones de la pestaña Básico en la configuración de NVDA, y que cualquiera puede cambiarse allí.

Conviene saber:

- La pregunta del volumen ofrece cuatro grados: Muy bajo, Bajo, Media y Fuerte. Si el control está entre dos grados, el paso dice el valor actual de 100 y señala el grado más cercano.
- Cuando una respuesta apaga un sonido, la guía dice lo que no va a oír.
- Si el tema activo no tiene archivo para el sonido que debería sonar en una vista previa, la guía lo dice, y la respuesta se aplica igualmente.
- Si la configuración no se puede guardar, la guía se queda en el resumen y dice que no se cambió nada.

#### 1. Pestaña General
- **Activar los temas de audio:** El interruptor principal del motor de temas de audio.
- **Seleccionar tema:** Una lista para elegir el tema de audio activo entre los instalados.
- **Sonidos opcionales:** Abre los paquetes de sonido opcionales que se pueden descargar para este complemento e indica cuántos hay.
- **Calidad de audio:** Una de tres grados de procesamiento. «Ligera» desactiva audio 3D, reverberación, volumen inteligente, envolvente suave, puerta de ruido, refuerzo de graves y recorte de silencio, y es la más barata en equipos lentos. «Media» activa volumen inteligente, envolvente suave y recorte de silencio. «Completa» lo activa todo, también el audio 3D y la reverberación.
- **Atajo de la baliza de audio:** Qué tecla coloca una baliza: NVDA+Alt+B, que deja NVDA+Shift+B para el informe de batería; NVDA+Shift+B en lugar de ese informe; o ningún atajo, y entonces la coloca la capa de comandos.
- **Acerca de / Quitar / Añadir nuevo:** Gestiona tus temas e instala uno nuevo desde un archivo .atp o .zip.
- **Tienda de temas:** Abre la tienda integrada para descargar temas de la comunidad.
- **Estudio de temas:** Abre el estudio para editar o remezclar el tema seleccionado.
- **Vista previa:** Reproduce una secuencia de sonidos de muestra del tema activo.
- **Reproducir sonidos en modo 3D:** Activa el procesamiento espacial del audio.
- **Anunciar roles:** Si NVDA anuncia roles como «botón» y «enlace».
- **Anunciar roles durante la lectura continua:** Si se anuncian los roles al leer sin parar; el botón «Seleccionar roles...» decide cuáles.
- **Usar el volumen del sintetizador de voz:** Vincula el volumen de los temas al de la voz de NVDA; sin la marca se ajusta a mano.
- **Atenuación de audio:** Baja el volumen de los temas mientras NVDA habla. Puedes elegir las categorías y el porcentaje.
- **Comportamiento alternativo:** Qué ocurre cuando no hay sonido para un rol o para el primer o último elemento: silencio, un sonido propio o el primer sonido disponible.
- **Los sonidos de estado suprimen el sonido del rol:** Si un elemento tiene sonido de estado, como una casilla marcada, el sonido del rol no suena, para no amontonar sonidos.
- **Reproducir un sonido para cada rol dentro de documentos y páginas web:** Desactivado de forma predeterminada. Activado, cada rol que NVDA anuncia dentro de un documento o una página web reproduce su sonido del tema, no solo los encabezados. Un rol sin archivo propio toma el sonido de su familia, así que un botón de alternancia suena como botón; los roles sin familia, como el texto estático, las tablas y las regiones, quedan en silencio, y el informe del tema dice cuántos son. Los roles contenedor, como documento, párrafo, sección, marco de texto, panel, ventana, aplicación y desconocido, siguen «Silenciar los sonidos del tema para elementos contenedor», activado de forma predeterminada, y no suenan. Las listas, tablas, grupos, regiones, artículos, puntos de referencia, formularios, menús y diálogos no son contenedores y conservan su sonido. La opción funciona con el motor Earcons and Speech Rules activado o desactivado, y el cambio se aplica al siguiente elemento sin reiniciar NVDA.
- **Lista negra de aplicaciones:** Nombres de ejecutables separados por comas en los que los temas de audio se desactivan por completo; también puedes elegir qué categorías de sonido se silencian allí.
- **Recargar un sonido del tema cuando cambia su archivo:** Un sonido que reemplaces o borres en la carpeta del tema cambia o se detiene en un par de segundos, sin reiniciar NVDA.
- **Preparar los sonidos del tema en segundo plano:** Decodifica los sonidos justo después de cargar el tema, en su propio hilo, para que el primer sonido no espere al decodificador.
- **Convertir a WAV o FLAC los sonidos que necesitan FFmpeg:** Reescribe en la carpeta del tema los sonidos que solo FFmpeg puede decodificar, para que después suenen sin FFmpeg. La conversión en sí sigue necesitando FFmpeg.
- **Sonidos de escritura:** Sonidos de máquina de escribir o de teclado mecánico: escritura espacial, asignación inteligente, limitarlos a las cajas de edición, elección del paquete y volumen. **Origen de los sonidos de escritura:** el paquete elegido (lo predeterminado), los sonidos del propio tema, o primero los del tema y después el paquete. Los paquetes importados se guardan en audio-themes-typing-sounds dentro de la carpeta de configuración de NVDA y sobreviven a las actualizaciones.
- **Gestión de la configuración:** Buscar actualizaciones, incluir versiones beta y exportar o importar toda la configuración, con temas, reglas y sonidos, en un solo archivo .atcfg.

### 2. Pestaña Motor de Audio
- **Normalización inteligente de volumen:** Ajusta dinámicamente sonidos silenciosos y fuertes a un nivel constante.
- **Envolvente suave:** Aplica micro desvanecimientos (fade-ins y fade-outs) para evitar chasquidos o clics en el audio.
- **Panoramización 3D suave:** Crea un efecto de deslizamiento cuando los objetos se mueven por la pantalla en lugar de saltar instantáneamente.
- **Caché en RAM:** Carga los sonidos en la memoria para una reproducción sin latencia.
- **Recortar silencio:** Elimina automáticamente las pausas silenciosas al principio y al final de los archivos de audio en función de un umbral personalizable.
- **Puerta de ruido (Noise Gate):** Elimina el silbido de fondo de bajo nivel de temas de audio mal grabados. Incluye controles para Umbral (Threshold), Ataque (Attack) y Liberación (Release).
- **Aumento de graves (Bass Boost):** Mejora las bajas frecuencias para dar a los sonidos más impacto. Incluye controles de Ganancia y frecuencia de Corte.
- **Modo de salida de audio:** Alterna entre audio espacial 3D completo (Estéreo) y centrado (Mono).
- **Audio espacial de barra de progreso:** Elige si las barras de progreso se panoramizan de izquierda a derecha en función de su porcentaje o de su ubicación física en la pantalla. También incluye un interruptor para elevar el tono a medida que aumenta el progreso.

#### 3. Pestaña Reverberación
Simula la acústica ambiental para hacer que los sonidos parezcan reproducidos en una sala física.
- **Activar reverberación:** Interruptor principal para efectos ambientales.
- **Tamaño de la sala:** Ajusta el tamaño percibido de la sala virtual.
- **Amortiguación (Damping):** Controla la rapidez con la que se absorben las frecuencias altas.
- **Nivel Húmedo / Seco (Wet / Dry):** Equilibra la cantidad de reverberación procesada frente al sonido limpio original.
- **Ancho (Width):** Ajusta la propagación estéreo de la cola de reverberación.

#### 4. Pestaña Formatos de Audio
- **Usar FFmpeg:** Activa el soporte para formatos de audio comprimidos como MP3, FLAC, M4A y OGG.
- **Estado de FFmpeg:** Muestra si FFmpeg está instalado. Si no, se proporciona un botón para descargarlo y extraerlo automáticamente (~12MB).
- **Convertir los sonidos del tema:** Los tres controles bajo FFmpeg. **Formato de destino** elige WAV, que suena en todas partes, o FLAC, sin pérdidas y más pequeño. **Convertir ahora todos los sonidos del tema** reescribe cada sonido de la carpeta del tema que necesite FFmpeg. El texto de debajo indica qué formatos suenan de forma nativa (WAV, OGG, MP3 y FLAC) y cuáles necesitan FFmpeg (M4A, AAC, OPUS, WMA, MP2 y AC3).

#### 5. Pestaña Earcons y Reglas de Voz
Un potente motor de reglas para la pronunciación fonética y sonidos de estado personalizados.
- **Lista de reglas:** Muestra todas las reglas activas filtradas por categoría (Rol, Estado, Texto, Carácter, etc.).
- **Editor de reglas:** Al añadir o editar una regla, puedes definir:
  - **Patrón / Valor:** El patrón Regex, rol o estado a coincidir.
  - **Tipo de acción:** Elige reproducir un Wave integrado, un archivo WAV personalizado, un pitido, ajustar la prosodia (tono/velocidad), reemplazar texto o no hacer nada.
  - **Acción de voz:** Decide si NVDA debe mantener el texto original, editar el texto hablado o ser silenciado por completo cuando la regla coincida.
  - **Ajustes de audio:** Control de volumen, desplazamientos de recorte de inicio/fin (en milisegundos), tono/duración para pitidos.
  - **Filtros:** Restringe la regla a aplicaciones específicas, títulos de ventanas o URLs de sitios web (soporta Regex).
- **Operaciones por lotes:** Exportar/Importar diccionarios de reglas, activar/desactivar todas las reglas o probar reglas directamente desde la interfaz.

#### 6. Pestaña Varios
Configuración avanzada para módulos de navegación.
- **Navegación por frases (Alt+Flechas):** Ajusta el volumen de los timbres en los límites de los párrafos, alterna los anuncios de formato, configura la omisión de referencias de Wikipedia, ajusta la reconstrucción de frases entre párrafos y define caracteres personalizados de separación de frases/cláusulas.
- **Navegación de texto (Alt+Shift+Flechas):** Ajusta el volumen de crujido y configura los comportamientos de los timbres al final del texto.
- **Navegación avanzada en el navegador (BrowserNav):** Ajusta los volúmenes de crujidos y pitidos durante la navegación de QuickSearch, y el volumen del timbre para omitir el desorden (Skip Clutter).
- **Capa de navegación (NVDA+Win+N):** Configura el tiempo de espera para salida automática, sonidos de acciones de capa, teclas de paso (pass-through) y activa o desactiva modos de navegación específicos.
- **Motor de navegación del navegador:** Cómo se disparan los sonidos del modo lectura. **Por eventos** (lo predeterminado) suena cuando ocurre el movimiento. **Temporizador de sondeo** es la forma anterior y comprueba la posición cada cierto tiempo.
- **Supresión del mismo elemento:** Cuántos milisegundos se impide que el mismo elemento vuelva a sonar (0 lo desactiva), para páginas que anuncian dos veces el mismo elemento.

#### 7. Pestaña Orden de Voz
- **Formato de anuncio global:** Cambia la forma en que NVDA lee los elementos globalmente (p. ej., Predeterminado: Nombre -> Rol -> Estado, o Estado -> Rol -> Nombre).
- **Personalización por rol:** Usa el cuadro de búsqueda para encontrar roles específicos (como Casilla de verificación o Enlace) y asígnales un formato de anuncio único.

#### 8. Pestaña Perfiles de Aplicación
- Cambia automáticamente las experiencias de audio según la aplicación activa.
- **Añadir perfil:** Introduce el ejecutable de una aplicación (p. ej., `chrome.exe`) y asigna un Tema de Audio y/o Paquete de Sonidos de Escritura específico que se activará instantáneamente cuando cambies a esa aplicación.

#### 9. Pestaña Búsqueda rápida y Marcadores
- Gestiona reglas de navegación específicas de dominio para la navegación web.
- Asigna teclas (como J o K) para saltar rápidamente a elementos específicos (QuickJump), omitir automáticamente menús desordenados (SkipClutter) o ejecutar scripts de Python personalizados en sitios web específicos.

#### 10. Pestaña Primer/Último Elemento
- **Activar detección de primer/último elemento:** Reproduce un sonido de tope único cuando llegas a la parte superior o inferior de una lista, menú o vista de árbol.
- **Alcance de detección:** Aplica esto universalmente a todos los roles, o selectivamente a roles específicos (usando el botón "Seleccionar roles").
- **Comportamiento para elementos individuales:** Decide si los elementos que son el único elemento en una lista deben tratarse como el primero, el último o ser ignorados por completo.

#### 12. Pestaña del Portapapeles
- Configura los anuncios sonoros del portapapeles al copiar, cortar o pegar contenido. Permite seleccionar sonidos personalizados y ajustar el volumen de las notificaciones del portapapeles.

#### 13. Pestaña de Emoji
- Configura el motor de mejora de emojis. Permite ajustar la pronunciación, el reemplazo de texto y el comportamiento del procesamiento de emojis en toda la interfaz.

### Uso del Audio Themes Studio V2

El Audio Themes Studio te permite crear y editar temas de audio. Para abrir el estudio:

1. Abra el menú de NVDA (NVDA+N).
2. Seleccione "Audio Themes Studio".

En el estudio, puedes:

- **Crear un nuevo tema de audio:** Te guiará a través del proceso de creación de un nuevo tema desde cero.
- **Personalizar un tema de audio existente:** Selecciona esta opción para modificar los sonidos de un tema instalado.
- **Grabar desde el micrófono:** ¡Ahora puedes grabar de forma nativa tu voz o cualquier sonido directamente desde tu micrófono para asignarlo a un evento de la interfaz!
- **Arrastrar y soltar:** Puedes arrastrar y soltar archivos de audio directamente en la ventana del Estudio para asignarlos rápidamente.
- **Tienda de temas en la nube:** Explora, previsualiza y descarga temas creados por la comunidad directamente desde el Estudio, sin necesidad de navegadores externos.

### Exportar tu Tema

Después de crear o editar un tema, puedes exportarlo como un archivo `.atp` para compartirlo con otros. Encontrarás la opción de exportación en la pantalla de edición.

## Reglas Avanzadas y Puntuación Fonética

Los Earcons (Iconos auditivos) y Reglas de Voz permiten que NVDA reproduzca earcons así como otros efectos de voz, como cambios de prosodia.

### Uso
1. Asegúrate de que el complemento esté habilitado. Pulsa NVDA+Alt+P para alternarlo.
2. Las reglas se pueden configurar mediante un cuadro de diálogo en el menú de opciones de NVDA.
3. Por defecto, tendrás un conjunto de reglas de audio predefinidas.
4. Las reglas se guardan en un archivo llamado `earconsAndSpeechRules.json` en tu directorio de configuración de usuario de NVDA.

### Detallismo del Estado (State Verbosity)
El complemento incluye una función que te permite silenciar y ocultar la voz o los sonidos para estados que puedan causar molestias constantes (por ejemplo, los estados "expandido" o "no seleccionado").
Para utilizar esta función:
1. Ve a la configuración de Reglas de Voz y edita el estado que deseas silenciar.
2. Marca la opción etiquetada **"Suprimir el desorden de estado" (Suppress state clutter)**.
3. Ahora puedes usar el atajo rápido para alternar el nivel de detalle cuando lo desees.
* Puedes alternar esta opción ya sea mediante el atajo de la capa **(NVDA+Shift+A y luego s)** o mediante el atajo directo **(NVDA+Alt+[)**.
* Cuando reduzcas el detallismo, cualquier estado para el que hayas habilitado esta opción será silenciado. Cuando vuelvas a aumentar el detallismo, el complemento volverá a leer todos los estados con normalidad.

## Funciones Avanzadas y Secretos

En este complemento están integradas una serie de funciones muy avanzadas que podrían no ser obvias a simple vista:

### 1. Capa de Navegación
- **Atajo:** `NVDA+Win+N`
- **Descripción:** Una vez que entras en esta capa, ya no necesitas mantener presionado `Alt`, `Shift` ni ninguna tecla modificadora para navegar. ¡Puedes usar solo las teclas de flecha!
- **Cómo usar:**
  - Usa las flechas Izquierda/Derecha para recorrer **27 modos de navegación diferentes** (Carácter, Palabra, Línea, Frase, Párrafo, Encabezado, Enlace, Botón, Campo de edición, Tabla, etc.).
  - Usa las flechas Arriba/Abajo para saltar al elemento anterior/siguiente según el modo actual.
  - Pulsa `C` para copiar el elemento actual al portapapeles.
  - Pulsa `S` para deletrear el elemento actual.
  - Pulsa `R` para leer todo a partir del elemento actual.
  - Pulsa `Escape` para salir de la capa.

  - **Salida automática:** Si la capa queda diez segundos sin pulsar una tecla, se cierra con un aviso sonoro.
  - **Paso de teclas:** Una tecla que no pertenece a la capa la cierra y pasa a Windows.
  - **Personalización:** En los ajustes, pestaña «Miscelánea», se activan o desactivan los modos y se ajustan los sonidos y el tiempo límite.

#### Los 27 modos de navegación

Los 27 modos se dividen en dos grupos: **modos de texto** (se navega por unidades de lectura) y **modos de elementos web** (se salta a elementos HTML concretos). Con las flechas izquierda y derecha se recorre todos los modos activados.

**Modos de texto (se mueven con las flechas arriba y abajo):**

1. **Carácter** — Moverse carácter a carácter (las flechas arriba y abajo envían las flechas izquierda y derecha)
2. **Palabra** — Moverse palabra a palabra
3. **Líneas** — Moverse línea a línea
4. **Frase** — Moverse frase a frase
5. **Párrafo** — Moverse párrafo a párrafo

**Modos de elementos web (las flechas arriba y abajo envían la tecla de navegación rápida de NVDA):**

6. **Encabezados** (`H`) — Saltar entre encabezados de todos los niveles
7. **Enlaces** (`K`) — Saltar entre enlaces
8. **Enlaces no visitados** (`U`) — Saltar solo entre enlaces no visitados
9. **Enlaces visitados** (`V`) — Saltar solo entre enlaces visitados
10. **Campos de formulario** (`F`) — Saltar entre campos de formulario (input, select, textarea)
11. **Botones** (`B`) — Saltar entre botones
12. **Campos de edición** (`E`) — Saltar entre campos de edición
13. **Casillas de verificación** (`X`) — Saltar entre casillas de verificación
14. **Cuadros combinados** (`C`) — Saltar entre cuadros combinados y listas desplegables
15. **Botones de opción** (`R`) — Saltar entre botones de opción
16. **Imágenes** (`G`) — Saltar entre imágenes y gráficos
17. **Listas** (`L`) — Saltar entre listas HTML
18. **Elementos de lista** (`I`) — Saltar entre elementos de lista uno a uno
19. **Tablas** (`T`) — Saltar entre tablas HTML
20. **Marcos** (`M`) — Saltar entre marcos y marcos incrustados (iframe)
21. **Artículos** (`A`) — Saltar entre artículos
22. **Regiones** (`D`) — Saltar entre regiones ARIA
23. **Separadores** (`S`) — Saltar entre separadores y líneas horizontales
24. **Comillas** (`Q`) — Saltar entre citas en bloque
25. **Objetos** (`O`) — Saltar entre objetos incrustados (Flash, Java, etc.)
26. **Bloques de texto** (`N`) — Saltar entre bloques de texto
27. **Búsquedas** (`F3`) — Saltar entre campos de búsqueda y la búsqueda en la página

> **Nota:** Cuando hay un modo de elementos web seleccionado, las flechas arriba y abajo envían la tecla de navegación rápida correspondiente (por ejemplo `H` para encabezados o `K` para enlaces), y NVDA salta al elemento anterior o siguiente que coincida en la página. Es lo mismo que pulsar esas teclas en el modo exploración de NVDA, pero sin necesidad de una tecla modificadora.


### 2. Sonar de Audio
- **Atajo:** `NVDA+Alt+R` (o `NVDA+Shift+A` y luego `r`)
- **Descripción:** Una función increíble que barre toda la ventana activa, recopila todos los controles en su interior (botones, listas, textos) y reproduce rápidamente sus sonidos asociados de izquierda a derecha en el espacio 3D. ¡Esto te da una "imagen" sónica del diseño de la ventana y de lo poblada que está!

### 3. Baliza de Audio (Beacon)
- **Atajo:** `NVDA+Shift+B` (o `NVDA+Shift+A` y luego `a`)
- **Descripción:** Puedes "soltar" una baliza de audio en la ubicación actual del objeto navegador. Esto es útil para marcar un objeto y rastrearlo contextualmente durante un barrido de Sonar de Audio.

### 4. Capa de Comandos de Temas de Audio
- **Atajo:** `NVDA+Shift+A`
- **Descripción:** En lugar de memorizar docenas de atajos, entra en esta capa y pulsa una sola tecla para ejecutar un comando:
  - `t` : Activar/desactivar Temas de Audio.
  - `p` : Alternar Earcons y Reglas de Voz.
  - `n` y `b` : Tema Siguiente/Anterior.
  - `Flecha Arriba` y `Flecha Abajo` : Aumentar/Disminuir el volumen del tema.
  - `s` : Alternar Detallismo del Estado.
  - `o` : Cambiar rápidamente el Orden de Voz (p. ej., Nombre y luego Rol, o Rol y luego Nombre).
  - `c` : Leer el nivel de encabezado actual.
  - `y` : Recorrer los temas.
  - `i` : Recorrer los sonidos de escritura.
  - `u` : Activar/desactivar sonidos de escritura.
  - `h` : Ayuda.

### 5. Informes de Objetos 3D
- **Atajo:** `NVDA+Tab`
- **Descripción:** Informa sobre el objeto actual bajo el cursor, pero mapea perfectamente sus coordenadas de audio espacial 3D para que puedas escuchar su ubicación física exacta en tu pantalla en relación con el centro.

### 6. Integración en la Bandeja del Sistema (System Tray)
- **Descripción:** El complemento inyecta opciones de acceso rápido directamente en el menú de la bandeja del sistema de NVDA. Puedes hacer clic derecho en el icono de NVDA junto al reloj en tu barra de tareas para acceder al instante al "Audio Themes Studio" o activar y desactivar los temas sin necesidad de abrir el diálogo completo de preferencias.

### 7. Sonidos del Estado del Sistema (System Status Sounds)
- **Descripción:** Reproduce señales de audio para eventos a nivel del sistema, como la conexión/desconexión de dispositivos USB, cambios en la energía de CA, estado de la batería, conectividad de red y suspensión/reactivación del sistema. Todos los eventos se supervisan a través de las notificaciones nativas de Windows (sin sondeo).
- **Eventos:**
  - **Energía de CA conectada/desconectada:** Reproduce un sonido cuando conectas o desconectas el cable de alimentación de tu portátil.
  - **Batería baja/crítica/llena:** Reproduce alertas basadas en umbrales cuando el nivel de la batería cae por debajo de porcentajes configurables o cuando está completamente cargada.
  - **Dispositivo USB conectado/desconectado:** Detecta la conexión o eliminación de cualquier dispositivo USB (teclados, ratones, memorias USB, etc.).
  - **Montaje/desmontaje de volumen de almacenamiento:** Detecta la asignación de letras de unidad para unidades flash, discos duros externos y tarjetas SD.
  - **Red conectada/desconectada:** Comprueba el estado de la conectividad en intervalos configurables y reproduce un sonido al cambiar de estado.
  - **Reactivación/suspensión del sistema:** Reproduce sonidos cuando el equipo sale del modo de suspensión o entra en él.
- **Sonidos personalizados:** Coloca archivos `.wav` en la carpeta de tu tema con estos nombres:
  `sys_ac_plug.wav`, `sys_ac_unplug.wav`, `sys_battery_low.wav`, `sys_battery_critical.wav`, `sys_battery_full.wav`, `sys_usb_plug.wav`, `sys_usb_unplug.wav`, `sys_volume_plug.wav`, `sys_volume_unplug.wav`, `sys_network_connect.wav`, `sys_network_disconnect.wav`, `sys_wake.wav`, `sys_sleep.wav`
- **Configuración:** Abre la Configuración de NVDA -> Temas de Audio Avanzados -> pestaña "Estado del Sistema" para activar/desactivar eventos individuales, ajustar el volumen y establecer los umbrales de la batería.

## Atajos de Teclado

| Tecla | Acción |
| --- | ------ |
| **NVDA+Alt+N** | Activar/desactivar Temas de Audio. Pulsa dos veces rápido para alternar los sonidos de escritura. |
| **NVDA+Alt+T** | Recorrer los Temas de Audio disponibles. |
| **NVDA+Alt+Y** | Recorrer los paquetes de sonidos de escritura disponibles. |
| **NVDA+Alt+K** | Activar/desactivar sonidos de escritura. |
| **NVDA+Alt+R** | Sonar de audio: Barre la ventana activa para crear un mapa de audio de sus elementos. |
| **NVDA+Shift+B** | Soltar/Quitar una Baliza de Audio en el objeto navegador actual. |
| **NVDA+Shift+A** | Entrar en la Capa de Comandos de Temas de Audio (pulsa esto, luego: h para ayuda, t para alternar, p para reglas, n/b para tema siguiente/anterior, flechas arriba/abajo para volumen, y/i/u para recorrer/alternar temas/escritura, a/r para baliza/sonar, s para detallismo, c para encabezado, o para orden). |
| **NVDA+Alt+P** | Alternar el complemento de Earcons y Reglas de Voz. |
| **NVDA+Alt+[** | Alternar el modo de información concisa de estado (Detallismo del Estado). |
| **NVDA+H** | Leer el nivel de encabezado actual. |
| **NVDA+Tab** | Informar sobre el objeto bajo el cursor con coordenadas de audio 3D completas. |
| **NVDA+Alt+S** | Leer la frase actual (SentenceNav). |
| **Alt+Flechas** | Navegación avanzada por frases. |
| **Alt+Win+Flechas** | Navegación avanzada por cláusulas. |
| **Alt+Shift+Flechas** | Navegación avanzada por párrafos. |
| **NVDA+Alt+Flechas** | Navegación Web avanzada (BrowserNav). |
| **Ctrl+Alt+J** | QuickSpeak: lectura rápida según el marcador QuickSpeak de BrowserNav (solo en modo lectura). |
| **NVDA+Win+N** | Alternar la Capa de Navegación (navegación rápida sin modificadores). |
| **Ctrl+C / X / V** | Copiar, Cortar y Pegar con anuncios de audio. |
| **Ctrl+A** | Seleccionar todo con anuncio de audio. |
| **Ctrl+Z / Y** | Deshacer y Rehacer con anuncios de audio. |
| **Ctrl+Shift+V** | Pegar texto sin formato con anuncio de audio. |
| **Ctrl+Shift+Z** | Rehacer alternativo con anuncio de audio. |

## Compatibility & Requirements
- **NVDA Version:** Requires NVDA 2026.1.0 or later.
- **Last Tested NVDA Version:** 2027.1.0
- **Operating System:** Windows 10 or Windows 11.

## Source Code & Repository
You can view the source code, report issues, or contribute to the project on GitHub:
[Advanced Audio Themes Repository](https://github.com/HassanAlBarshoumy/advanced_audio_themes)

## Change Log

### Version 10.0 a 10.22

- **Versión 10.22 a 10.15:** El complemento ya no se traga una tecla ni se bloquea dentro del enganche del teclado: la decisión de NVDA pasa, y el segundo Tabulador de un cuadro de diálogo vuelve a llegar. El parche que recupera el gestor de gestos de NVDA va arreglado con ello.
- **Versión 10.14:** Una actualización ya no borra tu trabajo: la tarea de desinstalación que se ejecutaba en cada actualización eliminaba toda la carpeta de temas de audio, y con ella los temas creados o descargados y los paquetes importados. Tus temas, paquetes de sonido y ajustes se quedan donde están.
- **Versión 10.13:** La pestaña «General» de los ajustes vuelve a abrirse. La guía y la página guardaban el valor que devuelve addonHandler.initTranslation(), que es None, en lugar de la función que instala, así que pedir un texto lanzaba TypeError.
- **Versión 10.12:** La guía de configuración cabe en una pantalla pequeña o con el texto muy ampliado: el texto de cada paso se desplaza y los botones quedan debajo, así que «Listo» siempre se alcanza.
- **Versión 10.11:** La descarga vuelve a ser más pequeña: el paquete ya no lleva los scripts de herramientas del repositorio, y el complemento instalado no cambia.
- **Versión 10.10:** La guía de configuración lee cada paso después de que el foco se haya movido, así que la bienvenida y el resumen ya no se cortan tras su primera línea, y un guardado fallido te deja en el resumen en vez de en medio de las preguntas.
- **Versión 10.9:** Una versión publicada nunca se reconstruye, así que la suma de comprobación que verifica la tienda de complementos siempre coincide con el archivo publicado.
- **Versión 10.8:** La vigilancia de la carpeta que recarga un tema cuando cambian sus sonidos ahora también detecta en Windows un sonido nuevo o eliminado.
- **Versión 10.7:** Una nueva guía de configuración recorre los ocho controles de la pestaña «General» pregunta a pregunta, con tus palabras: cada respuesta se aplica al momento y oyes el sonido que produce, el teclado basta, Escape devuelve cada ajuste a su sitio y un resumen al final dice qué quedó configurado.
- **Versión 10.3:** Desactivar o recargar el complemento ya no deja a NVDA con el teclado o el habla sin responder: cada parche se retira por separado, y un parche que no se puede restaurar se informa.
- **Versión 10.2:** «Reproducir un sonido para cada rol dentro de documentos y páginas web» funciona ahora con el motor de Earcons y Reglas de Voz encendido o apagado, y un cambio surte efecto en el siguiente elemento sin reiniciar NVDA.
- **Versión 10.1:** La conversión de audio es fiel bit a bit: un archivo FLAC que llegaba por encima de 1,0 se escribe de nuevo dentro del rango válido, y se acabó la pérdida de un paso en cada archivo convertido.
- **Versión 10.0:** El motor de audio se compila desde el código de Steam Audio solo con las funciones que usa este complemento: phonon.dll baja de 50,50 MiB a 5,56 MiB, y el sonido no cambia.

### Versión 9.49

- **Versión 9.49:** Seguridad y estabilidad: la descarga de FFmpeg comprueba el archivo antes de extraerlo, desactivar el complemento cancela todo el trabajo programado, los sonidos de temas, portapapeles, escritura y estado del sistema crean su propio reproductor, y con puntuación fonética activa una pasada de habla ya no lanza un error.

### Versión 9.48

- **Versión 9.48:** Instalación arreglada: toda instalación y actualización fallaba porque el instalador comprobaba una propiedad que NVDA no da a los complementos (`isPendingRemove`). La migración de temas al instalar está protegida, y el aviso de complementos en conflicto con su botón «Quitar seleccionados» vuelve a funcionar.

### Versión 9.46

- **Versión 9.46:** Limpieza: se corrigieron un patrón obsoleto en la puntuación fonética y una comparación de versiones que leía `9.46-beta` como la más antigua; se eliminaron más de cincuenta importaciones, variables y ramas que nunca se ejecutaban, y los valores por defecto incluidos coinciden con la especificación.

### Versión 9.45

- **Versión 9.45:** Fallos de uso corregidos: la importación de carpetas en el Estudio, la activación desde el menú o la bandeja y el abrir y guardar los ajustes, que devolvía cinco ajustes a sus valores por defecto sin avisar. El paquete es un 51,7 % más pequeño y el sonar 3D ya no ocupa el hilo de sonido.

### Versión 9.44

- **Versión 9.44:** Sonido e importación: los sonidos de temas y de escritura se decodifican de forma nativa en cualquier frecuencia y profundidad de bits, se admite FLAC, la reverb ya no pierde la posición estéreo, los sonidos de navegación rápida corresponden al elemento donde se aterriza, los sonidos suenan durante «Leer todo», y las importaciones están protegidas contra rutas maliciosas y bombas zip.

### Versión 9.40

- **Versión 9.40:** Arranque y velocidad: se corrigió un controlador de eventos que podía registrarse más de una vez por sesión, y el estado del sistema, el habla y los sonidos leen sus ajustes de la caché en lugar de tocar el archivo en cada evento.

### Versión 9.39

- **Versión 9.39:** Capa de comandos y fallos: F1 abre la ayuda en el idioma del usuario, H enumera todos los comandos de la capa, se corrigieron tres fallos en las colecciones de reglas y un descriptor de archivo que quedaba abierto con las ondas fonéticas, y la escritura suena más rápido.

### Versión 9.38

- **Versión 9.38:** Convivencia: resuelto el conflicto con NVDAExtensionGlobalPlugin, la regla de LÍNEA EN BLANCO funciona también con navegación por flechas, la flecha arriba del modo frase vuelve a moverse, y Emoji y Portapapeles tienen atajos propios (NVDA+Alt+E y NVDA+Alt+C).

### Versión 9.34

- **Versión 9.34:** Atajos: al abrir y cerrar los gestos de entrada se perdían todos los atajos asignados por el usuario; ya no. La capa de navegación tiene en este manual la tabla de todas sus teclas y la lista de los 27 modos.

### Version 9.33
- **Motor de Emoji:** Nuevo motor de procesamiento de emojis para mejorar la pronunciación y el manejo de emojis.
- **Anuncios del Portapapeles:** Señales de audio al copiar, cortar o pegar contenido.
- **Nuevo Tema HAS Future Sound:** Tema de audio futurista incluido de serie.
- **Corrección ZIP:** Solucionado un problema con la importación de temas en formato ZIP.
- **Endurecimiento Sistema:** Refuerzo de la estabilidad de los sonidos del estado del sistema.
- **Rendimiento:** Mejoras generales de rendimiento y optimización del motor de audio.
- **Gestos:** Nuevos gestos de entrada y mejoras en la asignación de atajos de teclado.

### Version 9.32
- **Sonidos de estado del sistema:** Added a completely new module to monitor and play sounds for system-level events (USB plug/unplug, AC power changes, battery status, network connectivity, and system wake/sleep) using native Windows notifications for zero lag.
- **Audio DSP Enhancements:** Completely rewrote the Bass Boost (Low-shelf filter) and Noise Gate algorithms to support correct attack/release times and improved sound quality. Added a full UI in the settings panel to control these DSP effects.
- **3D Spatial Audio Fixes:** Resolved an issue causing lag in 3D audio playback for progress bars.

### Version 9.30 - 9.31
- **Universal First/Last Item Detection:** Added support for first/last item detection for *all* NVDA roles, instead of just lists and menus.
- **Advanced Detection Modes:** Introduced 3 detection modes (smart, strict, any_sibling) with multi-hop traversal to guarantee accurate detection of the first and last elements even in complex web layouts.

### Version 9.27 - 9.28
- **Role vs State Sounds Priority:** Fixed an issue where state sounds (like "checked") were wrongly suppressing role sounds (like "checkbox").
- **Fallback Behaviors:** Added custom fallback settings for first/last item sounds, allowing users to select custom sounds or bypass missing roles.
- **Heading Support:** Added support for Heading levels 7, 8, and 9.

### Version 9.23 - 9.26
- **Sentence Navigation Fixes:** Fixed a bug causing NVDA to endlessly repeat sentences when reading Arabic text in VirtualBuffers.
- **NVDA 2026.2 Compatibility:** Migrated to the new `NVDAHelper.localLib.generateBeep` API to resolve deprecation warnings and ensure stability on future NVDA versions.
- **Auto-Update Fix:** Resolved a critical freeze in NVDA during the auto-update download process.

## Traductores
- **Español:** Hassan AlBarshoumy, Luis Carlos González Morales
- **Italiano:** Christian Cantelmi, Ciro Cantelmi
- **Ruso:** Valentin Kupriyanov
- **Chino:** Cary-rowen, Jerry
- **Alemán:** René L



### Versión 9.21 - 9.22
- **Mejoras de Importación:** Se agregó soporte para importar carpetas sin comprimir como temas, y un diálogo para elegir entre importar una carpeta o un archivo ZIP/.atp.
- **Actualización automática y Pre-lanzamiento:** Se agregaron casillas en la pestaña General para manejar actualizaciones automáticas y optar por versiones beta.

### Versión 9.20
- **Optimización de la Interfaz de Configuración:** Importantes mejoras de rendimiento en el diálogo de configuración. Se reemplazaron las cuadrículas lentas por ListCtrls rápidos y se implementó la carga diferida para las pestañas pesadas.
- **Caché de Temas:** Almacenamiento en caché de temas instalados para reducir la entrada/salida de archivos al inicio.

### Versión 9.11 - 9.13
- **Detección de Conflictos:** Se agregó un diálogo de inicio inteligente que detecta complementos de NVDA conflictivos (como plugins de temas de audio más antiguos) y permite al usuario deshabilitarlos o desinstalarlos de manera segura.

### Versión 9.4 - 9.10
- **Decodificación MP3 Nativa:** Se integró libmpg123 para una decodificación MP3 nativa y rápida sin depender completamente de FFmpeg.
- **Tubería de Procesamiento de Audio:** Se agregó almacenamiento en caché RAM para OGG, soporte para WAV de 24 bits, y se migraron completamente las características de DSP de audio (SmartVolume, Envelope, TrimSilence).
- **Traducciones:** Se completó el 100% de la localización para Árabe, Español, Italiano, Ruso, Alemán y Chino.