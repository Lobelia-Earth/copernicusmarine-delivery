# API reference

All the objects below are importable from `copernicusmarine_delivery`.

## Operations

```{eval-rst}
.. autopydantic_model:: copernicusmarine_delivery.Upload
   :inherited-members: BaseModel

   .. automethod:: add
   .. automethod:: submit

.. autopydantic_model:: copernicusmarine_delivery.Delete
   :inherited-members: BaseModel

   .. automethod:: add
   .. automethod:: submit

.. autopydantic_model:: copernicusmarine_delivery.Delivery
   :inherited-members: BaseModel

   .. automethod:: add
   .. automethod:: submit
```

## Draft delivery

```{eval-rst}
.. automodule:: copernicusmarine_delivery.draft

.. autofunction:: copernicusmarine_delivery.draft.create

.. autofunction:: copernicusmarine_delivery.draft.extend

.. autofunction:: copernicusmarine_delivery.draft.publish
```

## Delivery status

```{eval-rst}
.. autofunction:: copernicusmarine_delivery.delivery_status

.. autofunction:: copernicusmarine_delivery.list_deliveries
```

## Models

```{eval-rst}
.. autopydantic_model:: copernicusmarine_delivery.ResponseUpload
   :inherited-members: BaseModel

.. autopydantic_model:: copernicusmarine_delivery.ResponseDelete
   :inherited-members: BaseModel

.. autopydantic_model:: copernicusmarine_delivery.ResponseDelivery
   :inherited-members: BaseModel

.. autopydantic_model:: copernicusmarine_delivery.DeliveryModel
   :inherited-members: BaseModel

.. autoclass:: copernicusmarine_delivery.DeliveryStatus
   :members:
   :undoc-members:

.. autodata:: copernicusmarine_delivery.TimeframeLiteral
   :no-value:
```

## Exceptions

```{eval-rst}
.. autoexception:: copernicusmarine_delivery.AuthenticationError

.. autoexception:: copernicusmarine_delivery.DraftDeliveryNotFoundError

.. autoexception:: copernicusmarine_delivery.InvalidDeliveryIdsError

.. autoexception:: copernicusmarine_delivery.InvalidDeliverySizeError

.. autoexception:: copernicusmarine_delivery.InvalidFilesError

.. autoexception:: copernicusmarine_delivery.NoSuccessfulUploadsError
```
