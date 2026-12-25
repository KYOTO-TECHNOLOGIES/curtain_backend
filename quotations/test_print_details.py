from django.test import SimpleTestCase

from customers.models import Customer
from quotations.models import Quotation
from quotations.serializers import QuotationDetailSerializer


class QuotationPrintCustomerTests(SimpleTestCase):
    def test_print_details_include_company_and_complete_customer_address(self):
        customer = Customer(
            company_name='Sample Interiors LLC',
            address_line_1='  Villa 24  ',
            address_line_2='  Palm Residence  ',
            city=' Dubai ', state='', postal_code=' 12345 ', country=' UAE ',
        )
        quotation = Quotation(customer=customer)
        serializer = QuotationDetailSerializer()

        self.assertEqual(
            serializer.get_customer_address(quotation),
            'Villa 24\nPalm Residence\nDubai, 12345, UAE',
        )
        self.assertEqual(
            serializer.fields['customer_company_name'].get_attribute(quotation),
            'Sample Interiors LLC',
        )

    def test_print_address_omits_empty_lines_and_locality_parts(self):
        quotation = Quotation(customer=Customer(
            address_line_1='  ', address_line_2='', city='Dubai',
            state=' ', postal_code='', country='UAE',
        ))
        self.assertEqual(
            QuotationDetailSerializer().get_customer_address(quotation),
            'Dubai, UAE',
        )

    def test_print_address_can_be_empty(self):
        quotation = Quotation(customer=Customer(country=''))
        self.assertEqual(QuotationDetailSerializer().get_customer_address(quotation), '')
