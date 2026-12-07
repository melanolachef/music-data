-- Teste de reconciliação (Bronze -> Gold): garante 0 multiplicação de linhas e 0 perda silenciosa
with bronze_count as (

    select count(*) as total
    from {{ ref('stg_lastfm_scrobbles') }}

),

gold_count as (

    select count(*) as total
    from {{ ref('fato_scrobbles') }}

)

select
    b.total as silver_scrobbles,
    g.total as gold_scrobbles
from bronze_count b
cross join gold_count g
where b.total <> g.total
