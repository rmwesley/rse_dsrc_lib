from ..globals import DEFAULT_TD_PATH
import logging
td_config_logger = logging.getLogger(__name__)


default_td_txt_path = DEFAULT_TD_PATH

def get_default_toll_domain_name():
    try:
        with default_td_txt_path.open() as txt_file:
            return txt_file.read()
    except FileNotFoundError:
        td_config_logger.error('No default TD set!! Using hardcoded value (TIS) instead.')
        return 'TIS'
