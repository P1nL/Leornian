ALTER TABLE knowledge.document_versions DROP CONSTRAINT document_versions_format_check,
    ADD CHECK (format IN ('text','markdown','html','pdf','png','jpeg','docx','pptx','epub','bibtex','xlsx'));
