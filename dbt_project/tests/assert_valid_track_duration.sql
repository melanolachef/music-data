-- Regra de negócio: faixas enriquecidas devem ter duração positiva e plausível (<= 2 horas)
select
    musica_sk,
    track_name,
    duration_ms
from {{ ref('dim_musicas') }}
where duration_ms is not null
  and (duration_ms <= 0 or duration_ms > 7200000)
