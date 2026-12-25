{# Keeps DuckDB busy, so each model takes a moment like it would in a warehouse. #}
{% macro busy(size) %}
(select sum(hash(a.range + b.range) % 7) from range({{ size }}) a, range(20000) b) as work
{% endmacro %}
