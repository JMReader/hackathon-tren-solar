# Cómo se elige la estructura de cada borrador

Se revisaron seis publicaciones públicas para identificar cómo sus autores presentan un logro. La muestra es cualitativa. En X se usó el texto visible en el índice público, que puede quedar truncado o requerir inicio de sesión para ver el resto. Estos ejemplos no permiten atribuir conversiones, entrevistas ni contrataciones a una forma de escribir.

## Publicaciones y decisiones de redacción

| Red | Contexto | Qué se observa en la publicación | Qué toma el redactor |
| --- | --- | --- | --- |
| LinkedIn | Logro laboral | [Jesús David Cosano Cejudo](https://es.linkedin.com/posts/jes%C3%BAs-david-cosano-cejudo-12669045_he-ganado-tres-horas-activity-7468692856761942016-Sg8F) explica cómo cambió su jornada al automatizar tareas de depósito. | Mostrar una tarea, la intervención y su efecto cotidiano. Comparar tiempos sólo si ambos figuran en el relato aprobado. |
| LinkedIn | Hackathon | [Matias Bueno](https://es.linkedin.com/posts/matias-daniel-bueno_hackathon-dataengineer-fintech-activity-7500204540776845313-Tbxi) cuenta hasta dónde llegó el equipo, qué hizo él y qué aprendió de otras áreas. | Abrir con el hito y distinguir la entrega grupal del aporte personal. Conservar la diferencia entre participar, presentar y ganar. |
| LinkedIn | Proyecto | [Gabriel Valle](https://es.linkedin.com/posts/gabrielvalle-content_hola-a-todos-quer%C3%ADa-contarles-que-despu%C3%A9s-activity-7512641857173094400-1as-) relaciona la dispersión de ofertas laborales con acciones que permite su portal. | Presentar la necesidad y mostrar cómo una persona usaría la solución. |
| X | Logro laboral | [Lindsey Moppert](https://x.com/lindseymopptv/status/1991624757763244288) anuncia su incorporación como reportera y la conecta con su regreso a la ciudad. | Nombrar el cambio profesional y sumar un detalle personal respaldado. |
| X | Hackathon | [Akshat Kasera](https://x.com/AkshatKasez/status/2045461896464396375) identifica la herramienta y el evento al comienzo y describe cómo depurar una ejecución fallida. | Unir creación y evento. Elegir una acción concreta de la demostración. |
| X | Proyecto | [Keith Townsend](https://x.com/CTOAdvisor/status/1923870534195913191) presenta un aprendizaje de programación mediante una interacción de su aplicación. | Contar el avance a través de una función o un aprendizaje puntual. |

## Cómo se aplica

[El selector local](../api/app/llm/prompts.py) toma únicamente los hechos aprobados. Primero busca una mención explícita de hackathon. Después busca indicios de trabajo o un hecho categorizado como impacto. En los demás casos elige la estructura de proyecto. Es una heurística que puede equivocarse, por ejemplo, si el impacto corresponde a un proyecto personal.

El modelo recibe sólo la guía para la red y el contexto elegidos. Se omiten los pasos para los que falte evidencia. El modelo recibe sólo las muestras de escritura de la red seleccionada para ajustar el estilo. Los ejemplos públicos quedan en este documento. Generar un borrador no dispara búsquedas ni incorpora textos, nombres, enlaces o cifras de esas referencias.

| Extensión solicitada | LinkedIn | X |
| --- | --- | --- |
| Corta | Un párrafo, hasta 500 caracteres | Una frase, hasta 140 caracteres |
| Media | Dos o tres párrafos, hasta 1200 caracteres | Hito y detalle, hasta 220 caracteres |
| Larga | Proceso y resultado, hasta 3000 caracteres | Un post con contexto, hasta 280 caracteres |

Los valores son topes de generación del producto. Si falta información se puede terminar antes. Al omitir la extensión se usa la guía media con el máximo histórico de cada red. La edición posterior conserva el máximo de 3000 o 280 caracteres según la red.
