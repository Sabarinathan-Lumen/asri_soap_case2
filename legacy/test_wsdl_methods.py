"""
Quick script to inspect WSDL methods
"""
import zeep
from zeep import Client
from zeep.transports import Transport
from requests import Session

print("Checking ARM ODO WSDL methods...")
print("="*60)

try:
    session = Session()
    transport = Transport(session=session)
    client = Client(wsdl="http://amd-armprod.level3.com:80/arm-odo-webservice/services/ODOServices.wsdl", transport=transport)
    
    print("\nAvailable operations:")
    for service in client.wsdl.services.values():
        print(f"\nService: {service.name}")
        for port in service.ports.values():
            operations = sorted(port.binding._operations.values(), key=lambda op: op.name)
            for operation in operations:
                print(f"  - {operation.name}")
                
    # Show the updateResourceByProject operation details
    print("\n" + "="*60)
    print("Details for updateResourceByProject:")
    print("="*60)
    binding = list(list(client.wsdl.services.values())[0].ports.values())[0].binding
    if 'updateResourceByProject' in binding._operations:
        op = binding._operations['updateResourceByProject']
        print(f"\nInput: {op.input.body.type.name if op.input and op.input.body else 'N/A'}")
        
        # Try to show the input structure
        if op.input and op.input.body:
            input_type = op.input.body.type
            print(f"\nInput structure:")
            try:
                print(client.wsdl.types.get_type(input_type.qname))
            except:
                pass
                
except Exception as e:
    print(f"Error: {e}")
