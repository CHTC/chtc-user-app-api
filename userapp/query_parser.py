# Parser to handle filters on arbitrary fields
#
# Based on the PostgREST filter params:
# https://postgrest.org/en/stable/references/api/resource_embedding.html?highlight=filter#embedded-filters
#

import urllib.parse
from dataclasses import dataclass
from datetime import date, datetime
from functools import lru_cache
from typing import Union

from multidict import MultiDict
import starlette.requests
import logging
from fastapi import FastAPI, HTTPException, Request

from sqlalchemy.sql.expression import SQLColumnExpression
from sqlalchemy import or_, and_, Column, not_, func, distinct, cast, String, case, true

VALID_OPERATORS = ["not", "eq", "lt", "le", "gt", "ge", "ne", "like", "ilike", "in", "is"]

log = logging.getLogger(__name__)


class ParserException(Exception):
    pass


def get_filter_query_params(request: Request) -> list[tuple[str, str]]:
    """Returns the query params that are not page or page_size"""

    return [*filter(lambda x: x[0] not in ["page", "page_size"], request.query_params.multi_items())]


def cast_to_column_type(column: Column, value):
    try:
        if value == "null":
            return None

        # If value is a string and the column is a boolean, then cast to boolean
        if column.type.python_type == bool:
            return value.lower() == "true"

        # datetime(str) is not a constructor, so timestamps are parsed from ISO 8601
        if issubclass(column.type.python_type, (datetime, date)):
            return column.type.python_type.fromisoformat(value)

        return column.type.python_type(value)
    except Exception:
        raise ParserException(
            f"Value ({value}) could not be cast to appropriate python type ({column.type.python_type})"
        )


# Expectation is that the query will be formatted like so
# field=eq.value
# which translates to
# field = 'value'


@dataclass
class QueryParameter:
    column: Union[Column, str]
    operators: list[str]
    value: str

    def __str__(self):
        return f"{self.column} {self.operators} {self.value}"

    def is_mapped_to_column(self) -> bool:
        return isinstance(self.column, Column)

    def get_operator_expression(self):
        return self._get_operator_expression(self.column, self.operators, self.value)

    @staticmethod
    def _get_operator_expression(column: Column, operators, value: str):

        if len(operators) == 0:
            raise ParserException(f"Query parameters invalid")

        match operators[0]:
            case "not":
                return not_(
                    QueryParameter._get_operator_expression(column, operators[1:], value)
                )

            case "eq":
                value = cast_to_column_type(column, value)
                return column.__eq__(value)

            case "lt":
                value = cast_to_column_type(column, value)
                return column.__lt__(value)

            case "le":
                value = cast_to_column_type(column, value)
                return column.__le__(value)

            case "gt":
                value = cast_to_column_type(column, value)
                return column.__gt__(value)

            case "ge":
                value = cast_to_column_type(column, value)
                return column.__ge__(value)

            case "ne":
                value = cast_to_column_type(column, value)
                return column.__ne__(value)

            case "is_distinct_from":
                value = cast_to_column_type(column, value)
                return column.is_distinct_from(value)

            case "is_not_distinct_from":
                value = cast_to_column_type(column, value)
                return column.is_not_distinct_from(value)

            case "like":
                if value[0] != "%" or value[-1] != "%":
                    value = f"%{value}%"

                value = cast_to_column_type(column, value)
                return column.like(value)

            case "ilike":
                if value[0] != "%" or value[-1] != "%":
                    value = f"%{value}%"

                value = cast_to_column_type(column, value)
                return column.ilike(value)

            case "in":
                if value[0] != "(" or value[-1] != ")":
                    raise ParserException(
                        f"Query param value for in must be in form (x,y,z)"
                    )

                values = value[1:-1].split(",")
                clean_values = map(lambda x: cast_to_column_type(column, x), values)

                return column.in_(clean_values)

            case "is":
                if value.lower() == "false":
                    return column.is_(False)
                elif value.lower() == "true":
                    return column.is_(True)
                elif value.lower() == "null":
                    return column.is_(None)
                else:
                    raise ParserException(
                        f"Query params outside valid set: {operators}"
                    )

            case "_":
                raise ParserException(f"Query params outside valid set: {operators}")


class QueryParser:
    """Used to parse the query parameters from the request"""

    VALID_OPERATORS = VALID_OPERATORS

    def __init__(self, columns: list[Column], query_params: list[dict] | None, aliases: dict[str, str] | None = None):

        # If no query params, then set to empty list
        if query_params is None:
            query_params = []

        self.columns = {c.name: c for c in columns}
        # Other names a filter may use for a column (a renamed column's old name); only for lookups,
        # so the column is not selected twice
        self.filter_columns = {**self.columns, **{alias: self.columns[target] for alias, target in (aliases or {}).items()}}
        self.query_params = query_params

    def where_expressions(self):
        """Returns the where expressions for the query"""

        where_expressions = []

        for query_param in self.decomposed_query_params.values():

            or_group = self.get_or(query_param)
            if or_group is not None:
                where_expressions.append(or_group)
                continue

            # If the column is not mapped to a column, then skip
            if not query_param.is_mapped_to_column():
                continue

            if query_param.operators[0] not in ["group_by", "order_by"]:
                where_expressions.append(
                    query_param.get_operator_expression()
                )

        if len(where_expressions) == 1:
            return where_expressions[0]

        else:
            # true() is the identity for AND; it also keeps and_() valid (not
            # deprecated) when where_expressions is empty.
            return and_(true(), *where_expressions)


    def get_or(self, query_param: QueryParameter):
        """Handles the or operator for the query in format or=(col1.eq.val1,col2.lt.val2)"""

        if query_param.column == "or":
            if not query_param.value.startswith("(") or not query_param.value.endswith(")"):
                raise ParserException(f"Or operator must be in format or=(col1.eq.val1,col2.lt.val2)")

            or_expressions = []
            or_clauses = query_param.value[1:-1].split(",")

            for clause in or_clauses:
                clause_split = clause.split(".")

                if len(clause_split) < 2:
                    raise ParserException(f"Or clause is invalid: {clause}")

                column_name = clause_split[0]
                operators, value = self._decompose_encoded_expression(".".join(clause_split[1:]))

                col = self.filter_columns.get(column_name, column_name)

                if col == column_name:
                    raise ParserException(f"Column ({column_name}) not found in table for or operator")

                qp = QueryParameter(column=col, operators=operators, value=value)
                or_expressions.append(qp.get_operator_expression())

            return or_(*or_expressions)

        return None


    @lru_cache
    def get_group_by_column(self):
        """Returns the group by expressions for the query"""

        group_by_columns = []
        for query_param in self.decomposed_query_params.values():

            # If the column is not mapped to a column, then skip
            if not query_param.is_mapped_to_column():
                continue

            if query_param.operators[0] == "group_by":
                group_by_columns.append(query_param.column)

        if len(group_by_columns) > 1:
            raise ParserException(f"Only one group by expression is allowed")
        elif len(group_by_columns) == 0:
            return None

        return group_by_columns[0]

    def get_select_columns(self) -> list[Column]:
        """Returns the group by expression which does a string aggregation of distinct values in the other columns"""

        if self.get_group_by_column() is None:
            return [*self.columns.values()]

        columns = []
        for column in self.columns.values():
            if column.name == self.get_group_by_column().name:
                columns.append(column)
            else:
                columns.append(
                    case(
                        (func.count(distinct(cast(column, String))) > 5, "Multiple Values"),
                        else_=func.STRING_AGG(distinct(cast(column, String)), ",")
                    ).label(column.name)
                )

        return columns

    def get_order_by_columns(self):
        """Returns the order by expressions for the query"""

        order_by_columns = []

        for query_param in self.decomposed_query_params.values():

            # If the column is not mapped to a column, then skip
            if not query_param.is_mapped_to_column():
                continue

            if query_param.operators[0] == "order_by":
                # Check if the order_by is valid
                if query_param.value not in ["asc", "desc"]:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Query is invalid. Use asc or desc for order_by"
                    )

                if query_param.value == "asc":
                    order_by_columns.append(query_param.column.asc())
                else:
                    order_by_columns.append(query_param.column.desc())

        return order_by_columns

    @property
    @lru_cache
    def decomposed_query_params(self):
        return self._decompose_query_params()

    def _decompose_query_params(self) -> MultiDict[QueryParameter]:
        decomposed_query_params = MultiDict()

        for column_name, encoded_expression in self.query_params:

            # Special handling for or operator
            if column_name == "or":
                decomposed_query_params.add(
                    column_name,
                    QueryParameter(column=column_name, operators=[], value=encoded_expression)
                )
                continue

            operators, value = self._decompose_encoded_expression(encoded_expression)
            value = urllib.parse.unquote(value)

            col = self.filter_columns.get(column_name, column_name)

            if col == column_name:
                log.warning(f"Column ({column_name}) not found in table, potential error")

            decomposed_query_params.add(
                column_name,
                QueryParameter(column=col, operators=operators, value=value)
            )

        return decomposed_query_params

    def _decompose_encoded_expression(self, encoded_expression) -> tuple:
        encoded_expression_split = encoded_expression.split(".")

        # If group_by or order_by, then there is no value
        if len(encoded_expression_split) == 1:
            if encoded_expression_split[0] not in ["group_by"]:
                raise ParserException(f"Query is invalid.")

            return encoded_expression_split[:1], ""

        elif len(encoded_expression_split) == 2:
            return encoded_expression_split[:1], encoded_expression_split[1]

        else:
            if encoded_expression_split[0] == "not":
                if encoded_expression_split[1] in self.VALID_OPERATORS:
                    return encoded_expression_split[0:2], ".".join(
                        encoded_expression_split[2:]
                    )

                else:
                    raise ParserException(
                        f"Query is invalid. Use these Operators only {self.VALID_OPERATORS}"
                    )

            elif encoded_expression_split[0] in self.VALID_OPERATORS:
                return encoded_expression_split[:1], ".".join(
                    encoded_expression_split[1:]
                )
