"""Restricted YAML input for explicitly selected Atlas CLI documents."""


def load_yaml(text):
    try:
        import yaml
    except ImportError as error:
        raise ValueError('YAML input requires optional PyYAML; JSON works without it') from error

    class Loader(yaml.SafeLoader):
        depth=0

        def compose_node(self, parent, index):
            if self.depth>=50:
                raise ValueError('YAML nesting exceeds the limit of 50')
            self.depth+=1
            try:
                return super().compose_node(parent,index)
            finally:
                self.depth-=1

        def construct_mapping(self, node, deep=False):
            result={}
            for key_node,value_node in node.value:
                key=self.construct_object(key_node,deep=deep)
                if not isinstance(key,str) or key in result:
                    raise ValueError('YAML mapping keys must be distinct strings')
                result[key]=self.construct_object(value_node,deep=deep)
            return result

    try:
        forbidden=(yaml.tokens.AnchorToken,yaml.tokens.AliasToken,yaml.tokens.TagToken)
        if any(isinstance(token,forbidden) for token in yaml.scan(text,Loader=Loader)):
            raise ValueError('YAML anchors, aliases and explicit tags are unsupported')
        loader=Loader(text)
        try:
            return loader.get_single_data()
        finally:
            loader.dispose()
    except yaml.YAMLError as error:
        raise ValueError('Invalid YAML document') from error
