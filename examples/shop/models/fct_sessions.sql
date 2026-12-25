-- depends_on: {{ ref('int_sessions') }}
{{ config(materialized='incremental', unique_key='id') }}

{# Each run brings in 3,200 new sessions, and 150 that changed. #}
{% if is_incremental() %}
select s.id, {{ busy(15000) }}
from (select max(id) as last_id from {{ this }}) t, range(t.last_id - 149, t.last_id + 3201) s(id)
{% else %}
select range as id, {{ busy(15000) }} from range(250000)
{% endif %}
