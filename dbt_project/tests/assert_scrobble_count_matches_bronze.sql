-- Teste de reconciliação (Bronze -> Gold): garante 0 multiplicação de linhas e 0 perda silenciosa
with silver_count as (

    select count(*) as total
    from {{ ref('stg_spotify_plays') }}

),

gold_count as (

    select count(*) as total
    from {{ ref('fato_scrobbles') }}

)

select
    s.total as silver_plays,
    g.total as gold_plays
from silver_count s
cross join gold_count g
where s.total <> g.total
