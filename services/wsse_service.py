from lxml import etree


class WSSEService:
    """
    Service for creating WS-Security headers for SOAP authentication
    """

    @staticmethod
    def create_wsse_header(username, password, must_understand=True):
        """
        Create WS-Security header for SOAP authentication
        
        Args:
            username: WSSE username
            password: WSSE password (token)
            must_understand: Whether to include mustUnderstand attribute
            
        Returns:
            etree.Element: WS-Security header element
        """

        if must_understand:
            header_element = etree.Element(
                "{http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd}Security",
                attrib={
                    "{http://schemas.xmlsoap.org/soap/envelope/}mustUnderstand": "1"
                }
            )
        else:
            header_element = etree.Element(
                "{http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd}Security"
            )

        user_token_elem = etree.SubElement(
            header_element,
            "{http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd}UsernameToken"
        )

        user_token_elem.set(
            "{http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-utility-1.0.xsd}Id",
            "UsernameToken-Python-Request"
        )

        user_node = etree.SubElement(
            user_token_elem,
            "{http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd}Username"
        )
        user_node.text = username

        pass_node = etree.SubElement(
            user_token_elem,
            "{http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd}Password"
        )

        pass_node.set(
            "Type",
            "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-username-token-profile-1.0#PasswordText"
        )

        pass_node.text = password

        return header_element

    @staticmethod
    def create_request_header(security_token):
        """
        Create request header with security token for ARM ODO service
        
        Args:
            security_token: Security token string
            
        Returns:
            etree.Element: Request header element
        """

        header_element = etree.Element(
            "{http://oss.amdocs.com/commonheader/1}requestHeader"
        )

        token_node = etree.SubElement(
            header_element,
            "{http://oss.amdocs.com/commonheader/1}securityToken"
        )

        token_node.text = security_token

        return header_element
