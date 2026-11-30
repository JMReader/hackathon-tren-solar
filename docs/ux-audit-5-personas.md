# Auditoría UX móvil — 5 perfiles críticos

**Fecha:** 2026-07 · **Alcance:** todo el flujo del joven en `web/` en viewport 390×844 (rango 375–430 px), simulando usuario real con sesión completa y también usuario nuevo sin sesión.
**Rutas auditadas:** `/`, `/onboarding` (3 pasos), `/app`, `/app/crear`, `/app/crear/[id]/revisar`, `/app/crear/[id]/publicar`, `/app/portfolio`, `/app/perfil`, `/p/[slug]`, `/p/demo`, `/login`, `/empresas`.
**Método:** recorrido completo con capturas móviles reales (Chrome headless, `isMobile` + touch), revisión de código de cada componente, y 5 walkthroughs cognitivos en primera persona.

---

## Hallazgos transversales (afectan a todos los perfiles)

| # | Hallazgo | Dónde | Severidad |
|---|----------|-------|-----------|
| T1 | **Targets táctiles por debajo de 44 px.** `Button sm`=32 px, `md`=40 px, `icon`=40 px, `icon-sm`=32 px; `SegmentedControl` items=32 px; `Input`=40 px; dots de paleta=36 px; fila del switch "CV descargable"≈24 px; nav landing=36 px. En un dedo pulgar sobre un colectivo esto genera errores de tap constantes. | `ui/button.tsx`, `ui/segmented.tsx`, `ui/input.tsx`, `palette-picker`, `editor-shell`, `landing/kit` | Crítica |
| T2 | **El botón "Grabar logro" queda debajo del fold** en `/app/crear` a 390×844: la card del recorder (orbe 160 px + prompt + footer) es demasiado alta y la acción principal del producto no se ve sin scroll. | `create.tsx` + `audio/recorder.tsx` | Crítica |
| T3 | **Toasts quedan ocultos detrás del BottomNav y de las barras sticky.** `toast-region` se fija a `bottom: 1.5rem`; el nav mide ~64 px y las barras de acción ~110 px encima del nav. La app sólo levantaba toasts en onboarding (`data-onboarding-actions`). Mensajes de error/éxito ("Revisá tu conexión", "Foto subida") se ven tapados o ni se ven. | `styles/components.css`, `app/shell.tsx`, barras sticky de `create`/`review`/`editor` | Alta |
| T4 | **El portfolio público Esencial (el default) no muestra fotos de proyectos.** El contrato `PublicItem.photo_url` existe, pero `templates/esencial.tsx` no lo renderiza: la prueba visual — lo primero que busca un recruiter — no llega a `/p/[slug]`. | `portfolio/templates/esencial.tsx` | Alta |
| T5 | **Mientras graba, la barra sticky dice "Falta grabar tu logro"** — el mensaje contradice lo que está pasando en pantalla (sí está grabando). | `create.tsx` | Media |
| T6 | **Ejemplos y placeholders tech-céntricos:** "Diseñadora UX/UI", "cómo ganaste algo en una hackathon". Para un técnico de oficio son señales de "esto no es para mí". | `onboarding.tsx`, `voice-sample.tsx` | Media |
| T7 | **Error de permiso de micrófono sin salida clara:** "Necesitamos permiso para usar el micrófono" no dice cómo habilitarlo. | `audio/use-recorder.ts` | Media |
| T8 | **La foto del logro ocupa hasta 256 px de alto** en la pantalla de publicar, empujando "Conectar / Copiar texto" debajo del fold. | `publish.tsx` | Baja |

---

## Perfil 1 — Técnico/oficio no tech (Jujuy)

*Android gama media, cableó un tablero, nunca usó LinkedIn ni tiene CV. Quiere contar lo que hizo con audio + foto sin confundirse.*

**Lo que funciona:** el flujo de 3 pasos "Contalo / Revisá / Copiá" es honesto y lineal; el recorder es un solo botón naranja enorme; "No guardamos el audio, solo el texto" baja la ansiedad; los posts se pueden copiar sin cuenta de LinkedIn (modo asistido).

**Fricciones exactas:**
- En `/app/crear` **no ve el botón de grabar** sin scrollear (T2). Su primer instinto es tocar el orbe, que no hace nada — el orbe no es botón. Riesgo de abandonar en el primer minuto.
- El paso 1 pide "Foto de perfil" y "Profesión" con placeholder "Ej: Diseñadora UX/UI" (T6). No hay ejemplo de oficios; puede sentir que la app es "para gente de sistemas".
- La palabra **"portfolio"** aparece en el nav y en "Primero subí tu CV" sin explicación: para alguien sin CV ni LinkedIn es vocabulario ajeno. El copy del CvGate lo salva parcialmente ("quien abre tu link…"), pero el gate exige un PDF que este perfil probablemente no tiene.
- Los `sm`/icon buttons de 32 px ("Elegir foto", "Editar", ✏️/🗑️ por dato) son difíciles de acertar en un Android medio (T1).
- En revisar, "Nuevo logro" abajo a la izquierda se lee como "volver" y puede interpretarse como descartar lo hecho (el copy ayuda: va a `/app/crear`, no borra).

**Lo que lo haría abandonar:** no encontrar cómo grabar en la primera pantalla; sentir que necesita CV/LinkedIn para participar.

## Perfil 2 — Estudiante / pasante de laboratorio o salud

*Exigente con la veracidad ("que la IA no invente nada"), comparte su portfolio por WhatsApp.*

**Lo que funciona — y es lo mejor de la app:** cada dato muestra **la cita textual** de su audio (`OriginBadge` "De tu audio" / "Lo sumaste acá" + `"…"`), los chips marcados `human`/`ai`, el banner "Revisalo bien: lo que dejes se publica como tuyo", y "Ramón revisó cada dato…" en la página pública. El transcript crudo queda a un scroll en el aside. Es un sistema de procedencia pensado de verdad.

**Fricciones exactas:**
- En móvil el aside con **transcript + foto queda debajo de toda la lista de datos** — la evidencia más fuerte para su desconfianza está última. (Aceptable, pero idealmente un link ancla "Ver mi audio transcrito" arriba.)
- El transcript dice "Transcripción automática (sin editar)" — bien — pero no hay indicio de *cuándo* se transcribió ni de que puede re-grabar; si la transcripción salió mal, la única vía es "Cambiar audio" a nivel logro, poco visible.
- En `/p/[slug]` las citas no llegan (el contrato público no las incluye) — flag para backend, fuera de alcance aquí. La leyenda "Lo contó por audio / Lo sumó al revisar" sí llega y es buena.
- Al compartir por WhatsApp, la página pública Esencial **no muestra la foto del logro** (T4): su evidencia visual no viaja en el link que manda.

**Lo que la haría abandonar:** que el portfolio público se vea "pelado" (sin foto) y que el transcript esté lejos al revisar.

## Perfil 3 — Junior tech / UX

*Compara contra ChatGPT, odia la fricción, quiere: entrar → audio → aprobar → publicar en mínimos clics.*

**Lo que funciona:** el camino feliz son ~4 taps (Grabar → Terminar → Continuar → Continuar → Copiar/Conectar); autosave de campos con "Guardando…"; drafts editables; X y LinkedIn con formato propio.

**Fricciones exactas:**
- **"Copiar texto" es `variant="dark"`** mientras el CTA visual naranja del paso es "Continuar" — la acción principal real de la pantalla (copiar/publicar) no tiene jerarquía primaria en ninguna de las dos cards.
- La foto del post empuja todo el panel de publicación debajo del fold (T8): el usuario veloz no ve ni "Conectar LinkedIn" ni "Copiar" en el primer pantallazo.
- Contador `164 / 3000` sin indicador de qué pasa si se pasa (¿se corta? ¿falla?) — detalle menor.
- El segmented LinkedIn/X de 32 px y los botones `sm` rompen la velocidad: apuntar mal = re-tap = fricción percibida (T1).
- En el editor de portfolio, "Abrir página" está en la barra sticky — bien — pero "Con Pro" (32 px) y los dots de paleta (36 px) son targets chicos en la sección que más "juguete" invita.

**Lo que lo haría abandonar:** sentir que publicar toma más taps/scans que copiar un post de ChatGPT y pegarlo.

## Perfil 4 — Trabajador joven en el colectivo, una mano, red inestable

*Pulgar, 2 minutos, feedback inmediato, botones grandes, recuperación clara si se corta.*

**Lo que funciona:** los datos del borrador se persisten en localStorage/logro (`useAchievementStore`) y el submit reintenta dejando inputs intactos; el audio vive en memoria local hasta subir; los toasts tienen retry implícito en errores ("Revisá tu conexión…"); BottomNav reachable con pulgar.

**Fricciones exactas:**
- **T1 es su problema #1:** con una mano, 32–40 px = errores. "Grabar" además está fuera del alcance del pulgar hasta scrollear (T2).
- **Los toasts de error quedan tapados por el nav/barras sticky (T3):** exactamente el feedback que necesita cuando se le corta la red ("Revisá tu conexión y probá de nuevo" puede ni verse).
- Mientras graba (audio 2 min máx), la barra dice "Falta grabar tu logro" (T5) y si el tiro se corta a mitad (`busy`), el mensaje inline aparece en el footer de la card — chico.
- Si la subida de foto falla, `photoError` se muestra dentro del FileInput — visible, bien — pero "Continuar" queda deshabilitado sin que el "Falta la foto del proyecto" explique que puede reintentar desde el mismo control. Aceptable.

**Lo que lo haría abandonar:** un tap fallido en "Grabar" + un error de red que no ve = "la app no anda".

## Perfil 5 — Recruiter / referente técnico en WhatsApp móvil

*Abre `/p/[slug]` en su celular y en 30 s decide si confía: fotos, citas, rol individual vs grupo, CV descargable.*

**Lo que funciona:** jerarquía limpia (nombre → headline → items), "revisó cada dato antes de publicarla", leyenda de origen por dato (audio vs edición), link "Descargar CV" cuando `cv_url` existe, Fecha/Rol/Impacto como hechos separados — escaneo rápido real.

**Fricciones exactas:**
- **La plantilla por defecto (Esencial) no renderiza `photo_url`** (T4): el item llega sin imagen — para "¿me muestro lo que hizo?" es la respuesta más débil. Las plantillas Galería/Caso sí muestran foto, pero el default es Esencial.
- En mock, `publish` escribe `photo_url: null` y `cv_url: null` — verificar que el backend real sí propague ambos (el front ya los consume).
- No hay quotes ni marca de "rol individual vs grupo" estructurado: "Rol" lo cubre parcialmente si el joven lo llenó. "Hicimos entre tres…" (demo) queda ambiguo sin campo de equipo — flag de producto, no de este PR.
- La página termina en "Hecho con Tren Solar" — el recruiter que quiere contactar no tiene CTA de contacto salvo el CV. Flag de producto.

**Lo que lo haría dudar:** un portfolio sin foto y sin CV visible en los primeros 30 segundos.

---

## Mejoras priorizadas (impacto × esfuerzo)

### Implementadas en este PR

| Prioridad | Mejora | Impacto | Esfuerzo | Perfiles |
|-----------|--------|---------|----------|----------|
| P0 | **Targets ≥44 px en todo el kit** (button sm/md/icon/icon-sm→44, segmented items, input, dots de paleta, fila del switch, nav landing) | Muy alto — corta la fuente #1 de errores de tap | Bajo (clases Tailwind) | Todos, esp. 1 y 4 |
| P0 | **CTA "Grabar" contextual en la barra sticky** de `/app/crear` cuando no hay audio + orbe algo más compacto en móvil (size-36→40 sm) + mensaje correcto mientras graba | Muy alto — la acción principal llega al pulgar | Medio | 1, 3, 4 |
| P0 | **Toasts por encima del nav y de las barras sticky** (`data-app-nav` / `data-app-actions` + regla `body:has()`, mismo patrón que `data-onboarding-actions`) | Alto — el feedback de error/éxito se ve | Bajo | 4, todos |
| P1 | **Foto del logro en la plantilla pública Esencial** (ya viene en el contrato) | Alto — evidencia visual para el recruiter | Bajo | 5, 2 |
| P1 | **"Copiar texto" como acción primaria** naranja y foto del post más baja en móvil (`max-h-48 sm:max-h-64`) | Medio-alto — la acción real gana jerarquía y se acerca al fold | Bajo | 3, 4 |
| P2 | **Copy inclusivo en onboarding:** placeholders multi-oficio, ejemplo de voz sin sesgo tech, aclaración de para qué sirve la foto de perfil | Medio — baja la sensación "no es para mí" | Bajo | 1 |
| P2 | **Error de micrófono accionable** (cómo habilitar el permiso) | Medio | Bajo | 1, 4 |
| P2 | Toasts: botón cerrar y acción con target mayor | Bajo-medio | Bajo | 4 |

### Propuestas (siguiente iteración — no en este PR)

| Prioridad | Mejora | Por qué queda fuera |
|-----------|--------|---------------------|
| P1 | Propagar `photo_url`/`cv_url` reales en publish + **quotes en el contrato público** (`PublicFact.quote`) | Requiere tocar contrato/backend (`api/`) — prohibido en esta tarea |
| P1 | Ancla "Ver mi audio transcrito" en el header de revisar | Requiere reestructurar el grid aside/lista |
| P2 | Campo estructurado "rol individual vs en equipo" en revisar → public | Cambio de datos + copy editorial |
| P2 | `fetch` con timeout/retry visible y modo "reintentando…" en submit | Cambio en `apiFetch`/cliente, riesgo de contrato |
| P3 | Onboarding: colapsar "Visibilidad para empresas" detrás de un "Opcional" en paso 3 | Cambio de flujo de consentimiento — necesita decisión de producto |
| P3 | CTA de contacto en `/p/[slug]` (mailto/WhatsApp) | Feature nueva, decisión de producto |
| P3 | Test E2E móvil automatizado del camino feliz | Infra de testing nueva |

---

## Cómo se verificó

- Capturas reales a 390×844 de las 12 rutas con sesión seedeada (perfil completo, foto `med_*`, logro aprobado, drafts, portfolio publicado) y usuario nuevo.
- `npm run lint` y `npm run build` limpios antes y después de los cambios.
- Revisión visual post-cambio de `/app/crear`, revisar, publicar, editor y `/p/demo`.
