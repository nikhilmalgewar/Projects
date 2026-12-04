class VectorStoreRetrieverTool:
    """
    Handles RAG operations over unstructured manuals and safety docs.
    Includes compliance checks for similarity limits.
    """
    def __init__(self, vector_db, min_similarity=0.35):
        self.db = vector_db
        self.min_similarity = min_similarity

    def query(self, text_query, source_filter=None):
        search_options = {"k": 5}
        if source_filter:
            search_options["filter"] = {"source": source_filter}
        results = self.db.similarity_search_with_relevance_scores(
            text_query,
            **search_options,
        )
        relevant_chunks = [
            (
                f"[Source: {document.metadata['source']}]\n"
                if document.metadata.get("source")
                else ""
            )
            + document.page_content
            for document, score in results
            if score >= self.min_similarity
        ]
        if not relevant_chunks:
            return None
        return "\n---\n".join(relevant_chunks)

class StructuredDataQueryTool:
    """
    Finds relevant rows in the loaded maintenance logs and inventory.
    """
    def __init__(self, dataframes):
        self.dataframes = dataframes

    def query(self, user_query):
        query = user_query.casefold()
        logs = self.dataframes.get("logs")
        inventory = self.dataframes.get("inventory")
        context = []
        matched_logs = None
        matching_codes = []
        if logs is not None and "Error_Code" in logs.columns:
            error_codes = logs["Error_Code"].dropna().astype(str).unique()
            matching_codes = [code for code in error_codes if code.casefold() in query]

        if logs is not None and (
            matching_codes
            or any(
                keyword in query
                for keyword in (
                    "error",
                    "fault",
                    "log",
                    "history",
                    "maintenance",
                    "how many",
                    "often",
                    "frequency",
                )
            )
        ):
            if matching_codes:
                matched_logs = logs[
                    logs["Error_Code"].fillna("").astype(str).str.casefold().isin(
                        code.casefold() for code in matching_codes
                    )
                ]
            else:
                matched_logs = logs
            context.append(
                f"Maintenance log matches ({len(matched_logs)} rows)"
                f"{self._source_label(logs)}:\n"
                f"{matched_logs.head(5).to_string(index=False)}"
            )

        wants_inventory = any(
            keyword in query for keyword in ("inventory", "stock", "part", "spare", "tool")
        )
        if inventory is not None and (wants_inventory or matched_logs is not None):
            context.append(
                f"Inventory rows{self._source_label(inventory)}:\n"
                + inventory.head(10).to_string(index=False)
            )

        if not context:
            return None
        return "\n\n".join(context)

    @staticmethod
    def _source_label(dataframe):
        sources = dataframe.attrs.get("sources", [])
        if not sources:
            return ""
        return " [Source: " + ", ".join(sources) + "]"