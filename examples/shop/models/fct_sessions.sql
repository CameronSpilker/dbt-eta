-- depends_on: {{ ref('int_sessions') }}
select 1 as id, {{ busy(15000) }}
