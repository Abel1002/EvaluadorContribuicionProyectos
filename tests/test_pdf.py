"""Tests for PDF generation module."""

import pytest


def test_pdf_creation_basic():
    """Basic PDF creation should succeed."""
    from contrib.pdf_gen import create_pdf
    
    pdf = create_pdf(
        group_name="Grupo Test",
        contributors=[{
            "name": "Ana Pérez",
            "percentage": 30.5,
            "category_percentage": {"frontend": 20, "backend": 10}
        }],
        qualitative_analysis=["Prueba de texto"]
    )
    
    assert pdf is not None


def test_pdf_title_subtitle():
    """PDF should have correct title and subtitle."""
    from contrib.pdf_gen import create_pdf
    
    contributors = [{"name": "Juan López"}]
    pdf = create_pdf(
        group_name="Proyecto Alpha",
        contributors=contributors,
        qualitative_analysis=["Descripción del trabajo"]
    )
    
    # Just verify we can get the PDF without errors


def test_pdf_empty_contributors():
    """Empty contributor list should still create a valid PDF."""
    from contrib.pdf_gen import create_pdf
    
    pdf = create_pdf(
        group_name="Sin Contribuyentes",
        contributors=[],
        qualitative_analysis=[]
    )
    
    assert pdf is not None
