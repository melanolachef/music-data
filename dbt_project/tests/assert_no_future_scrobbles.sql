-- Regra de negócio: nenhum scrobble pode possuir timestamp no futuro (tolerância de 1h para clock skew)
select
    scrobble_sk,
    played_at_utc
from {{ ref('fato_scrobbles') }}
where played_at_utc > now() + interval '1 hour'
