import * as cdk from 'aws-cdk-lib';
import * as ec2 from 'aws-cdk-lib/aws-ec2';
import * as ecs from 'aws-cdk-lib/aws-ecs';
import { Construct } from 'constructs';
import { BROWSER_SERVICE_PORT, EGRESS_PROXY_PORT, SERVICE_CONNECT_SCRAPE_TIMEOUT_SECONDS } from '../../config/constants';
import { EcsServiceConstruct } from '../l2/ecs-service';
import { serviceContainerImage } from '../l2/service-image';

export interface BrowserServiceProps {
  cluster: ecs.Cluster;
  egressProxySecurityGroup: ec2.ISecurityGroup;
  egressProxyServiceHost: string;
  serviceConnectNamespace: string;
  serviceName: string;
  vpcSubnets?: ec2.SubnetSelection;
}

export class BrowserService extends Construct {
  public readonly serviceConstruct: EcsServiceConstruct;

  constructor(scope: Construct, id: string, props: BrowserServiceProps) {
    super(scope, id);

    this.serviceConstruct = new EcsServiceConstruct(this, 'BrowserService', {
      cluster: props.cluster,
      serviceName: props.serviceName,
      image: serviceContainerImage('browser_service'),
      containerPort: BROWSER_SERVICE_PORT,
      appProtocol: ecs.AppProtocol.http,
      cpu: 1024,
      memoryLimitMiB: 2048,
      environment: {
        ENVIRONMENT: 'production',
        EGRESS_PROXY_URL: `http://${props.egressProxyServiceHost}:${EGRESS_PROXY_PORT}`,
        MAX_SESSIONS: '5',
      },
      vpcSubnets: props.vpcSubnets,
      serviceConnect: {
        advertise: true,
        namespace: props.serviceConnectNamespace,
        perRequestTimeout: cdk.Duration.seconds(SERVICE_CONNECT_SCRAPE_TIMEOUT_SECONDS),
        idleTimeout: cdk.Duration.seconds(SERVICE_CONNECT_SCRAPE_TIMEOUT_SECONDS),
      },
    });

    props.egressProxySecurityGroup.addIngressRule(
      this.serviceConstruct.securityGroup,
      ec2.Port.tcp(EGRESS_PROXY_PORT),
      'Browser service can call egress proxy',
    );
  }
}
