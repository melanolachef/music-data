with date_bounds as (

    select
        least(
            coalesce(min(played_date_local), date '2020-01-01'),
            date '2020-01-01'
        ) as start_date,
        greatest(
            coalesce(max(played_date_local), current_date),
            current_date
        ) + interval '365 days' as end_date
    from {{ ref('stg_lastfm_scrobbles') }}

),

calendar as (

    select
        gs::date as data
    from date_bounds,
    lateral generate_series(start_date, end_date, interval '1 day') as gs

)

select
    to_char(data, 'YYYYMMDD')::integer as tempo_sk,
    data,
    extract(year from data)::smallint as ano,
    extract(quarter from data)::smallint as trimestre,
    extract(month from data)::smallint as mes,
    case extract(month from data)::integer
        when 1 then 'Janeiro'
        when 2 then 'Fevereiro'
        when 3 then 'Março'
        when 4 then 'Abril'
        when 5 then 'Maio'
        when 6 then 'Junho'
        when 7 then 'Julho'
        when 8 then 'Agosto'
        when 9 then 'Setembro'
        when 10 then 'Outubro'
        when 11 then 'Novembro'
        when 12 then 'Dezembro'
    end as nome_mes,
    extract(week from data)::smallint as semana_ano,
    extract(day from data)::smallint as dia_mes,
    extract(isodow from data)::smallint as dia_semana_iso,
    case extract(isodow from data)::integer
        when 1 then 'Segunda-feira'
        when 2 then 'Terça-feira'
        when 3 then 'Quarta-feira'
        when 4 then 'Quinta-feira'
        when 5 then 'Sexta-feira'
        when 6 then 'Sábado'
        when 7 then 'Domingo'
    end as nome_dia_semana,
    extract(isodow from data) in (6, 7) as is_fim_de_semana,
    to_char(data, 'YYYY-MM') as ano_mes
from calendar
