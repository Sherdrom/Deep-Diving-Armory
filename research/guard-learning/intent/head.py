"""A removable binary head bound to an immutable parent, including its private Adam clock."""
import copy

from .model import attach, check, dump, parse, sha, validate
from .optimize import check_slots, train_batch


class Head:
    """Files contain numbers only. Registration and executor permissions belong to the host."""

    def __init__(self, parent, name):
        validate(parent)
        self.parent = sha(dump(parent))
        self.name = name
        self._model = copy.deepcopy(parent)
        attach(self._model, name)
        self._slots = {}

    def train(self, sequences, rate=.01):
        return train_batch(self._model, self._slots, sequences, {self.name: 1.},
                           selected=[self.name], rate=rate)

    def export(self):
        """Emit one complete, portable model, not the optimizer or an executable plugin."""
        validate(self._model)
        return dump(self._model)

    def detach(self):
        original = copy.deepcopy(self._model)
        del original['heads'][self.name]
        check(sha(dump(original)) == self.parent, 'parent changed')
        return original

    def save(self):
        self.detach()
        return dump(dict(schema='intent-binary-head/1', parent=self.parent, name=self.name,
                         weight=self._model['heads'][self.name], optimizer=self._slots))

    @classmethod
    def restore(cls, parent, data, digest):
        check(sha(data) == digest, 'head digest')
        record = parse(data)
        module = cls(parent, record['name'])
        check(record['parent'] == module.parent and record['schema'] == 'intent-binary-head/1',
              'head parent or schema')
        module._model['heads'][module.name] = record['weight']
        module._slots = record['optimizer']
        validate(module._model)
        check_slots(module._model, module._slots)
        check(set(module._slots) <= {module.name} and module.save() == data, 'head optimizer or fields')
        return module
