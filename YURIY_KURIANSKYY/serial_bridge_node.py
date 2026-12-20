import sys
import serial  
import rclpy  
from rclpy.node import Node   
from std_msgs.msg import Float32  

#Defining the temperature node
class TemperatureDisplay(Node):
    def __init__(self, uart):
        #Initializing the node function variables
        super().__init__('drill_sensor_bridge')
        self.get_logger().info('1Hz Temperature displayer is initialized')

        #Publisher + 'saving' the uart port value in the node
        self.publisher = self.create_publisher(Float32, '/rover/drill/temperature', 5)
        self.uart_port = uart

        #Definition of the value that holds the latest successfully measured value
        self.latest_measurement = None
        #Buffer, which holds the values read from the uart port
        self.measurement_buffer = ''

        
        #timer definitions and their periods
        timer_read_period = 0.01
        timer_publish_period = 1.0
        self.timer = self.create_timer(timer_read_period, self.update_temperature_value)
        self.timer = self.create_timer(timer_publish_period, self.publish_latest_measurement)

    #updating the temperature value
    def update_temperature_value(self):
        self.drain_uart_buffer()
        #split the received information from the buffer via '\n', to seperate the measurements
        while('\n' in self.measurement_buffer):
            evaluated, self.measurement_buffer = self.measurement_buffer.split(sep='\n', maxsplit=1)
            
            #try casting the received value into float
            try:
                _, float_eval = evaluated.split(sep=':', maxsplit=1)
                value: float = float(float_eval);
                self.latest_measurement = value
            except:
                self.get_logger().warning(f'Obtained an invalid value of temperature: {evaluated}. Value has been ignored.')

    #clear the port buffer and record all of its content in node's buffer 
    def drain_uart_buffer(self):
        self.measurement_buffer += self.uart_port.read(64).decode()


    #publish latest measurement
    def publish_latest_measurement(self):
        if self.latest_measurement is None:
            return
        msg = Float32()
        msg.data = self.latest_measurement
        self.publisher.publish(msg)







if __name__ == '__main__':
    rclpy.init()


    #verify if the port from which the node should read values is given
    #and if it's valid
    try:
        path_to_port: str = sys.argv[1]
        uart_port = serial.Serial(path_to_port, 9600, timeout=0)
    except IndexError:
        print("No valid port was provided")
        sys.exit(1)
    except serial.SerialException as e:
        print(f"Cannot open port, exited with an error: {e}")
        sys.exit(1)

    node = TemperatureDisplay(uart_port)
    
    #this was added so that keyboard interrupt isn't printed to the console
    #however if it is any other error, it will get send to the console – in 
    #this instance it is recommended looking into its cause
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    except Exception as e:
        print(f"An unexpected error has accured: {e}")
    finally:
        node.destroy_node()